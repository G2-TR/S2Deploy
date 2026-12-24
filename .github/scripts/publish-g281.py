"""Publish one 81 backend over SSH. The new executable arrives on stdin."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

SYNC = Path("/storage/sync/ng")
SITE = Path("site/G2CORE_FMCS_CN_0443/last")
ROOT = SYNC / SITE
CONTAINER_ROOT = Path("/sync") / SITE
PORTS = {"G2Work": 9883, "G2Call": 9885, "G2Chis": 9890, "G2Plat": 9892, "G2Jzxt": 9893}


def docker(*args, timeout=15):
    return subprocess.check_output(["docker", *args], text=True, timeout=timeout).strip()


def inside(*args, **kwargs):
    return docker("exec", "nginx", *args, **kwargs)


def preflight(name):
    if name not in PORTS or ROOT.resolve() != ROOT:
        raise ValueError("Unexpected 81 deployment target")
    mounts = json.loads(docker("inspect", "--format", "{{json .Mounts}}", "nginx"))
    sources = {m["Destination"]: m["Source"] for m in mounts}
    if sources.get("/sync") != str(SYNC) or sources.get("/etc/supervisor/conf.d") != "/home/dk/supervisor":
        raise RuntimeError("Unexpected nginx mounts")
    binary = ROOT / name
    if binary.is_symlink() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise RuntimeError(f"Missing installed executable: {binary}")
    inside("test", "-s", str(CONTAINER_ROOT / "Conf" / (name + ".ini")))
    inside("test", "-s", f"/etc/supervisor/conf.d/{name}.conf")
    return binary


def running_pid(name):
    # Verify both the process serving this port and the main G2 client's connection.
    target = f"{name}:{name}_0"
    pid = int(inside("supervisorctl", "pid", target))
    if pid <= 1:
        return None
    inside("test", f"/proc/{pid}/exe", "-ef", str(CONTAINER_ROOT / name))
    endpoint = f"127.0.0.1:{PORTS[name]}"
    listening = inside("ss", "-Hlnpt").splitlines()
    if not any(row.split()[3] == endpoint and f"pid={pid}," in row for row in listening):
        return None
    connected = inside("ss", "-Hntp", "state", "established").splitlines()
    if any(row.split()[3] == endpoint and '"G2",pid=' in row for row in connected):
        return pid
    return None


def restart(name):
    target = f"{name}:{name}_0"
    print(inside("supervisorctl", "restart", target, timeout=90), flush=True)
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        pid = running_pid(name)
        if pid:
            time.sleep(3)
            if running_pid(name) == pid:
                print(f"{target} running, PID {pid}, G2 connected on {PORTS[name]}", flush=True)
                return
        time.sleep(1)
    raise RuntimeError(f"{target} did not establish a stable connection to G2")


def receive(source, path, expected):
    digest = hashlib.sha256()
    with path.open("xb") as out:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    if digest.hexdigest() != expected:
        raise ValueError("SHA-256 mismatch")
    with path.open("rb") as f:
        header = f.read(20)
    if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
        raise ValueError("Expected a Linux amd64 executable")
    path.chmod(0o755)


def publish(name, expected, source):
    if name not in PORTS or not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("Invalid 81 service or digest")
    binary = preflight(name)
    # Keep staging on the destination filesystem. Only this service is locked.
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=f".{name}-") as folder:
        new = Path(folder) / "new"
        old = Path(folder) / "old"
        receive(source, new, expected)
        with open(f"/home/dk/supervisor/{name}.conf", "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.link(binary, old)
            os.replace(new, binary)
            try:
                restart(name)
            except BaseException:
                print(f"Restoring {name} after failed deployment", file=sys.stderr)
                os.replace(old, binary)
                restart(name)
                raise
    print(f"Published {name} SHA-256 {expected}")


if __name__ == "__main__":
    publish(*sys.argv[1:], sys.stdin.buffer)
