"""Build the 81-only bundle from S2Work master and its production output."""
import hashlib
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

# The G2 loading image is shared by both sites but is not tracked in S2Work.
G1_URL = "https://g2core.fmcs.cn/G2Demo/Run/Img/G1.png"
G1_SHA256 = "2260904aa26642378a3554b59d73654c83e40697f6a7cfa304d39307c7dc528a"


def shared_files(source):
    # Use tracked paths only. The runner reuses a checkout across builds.
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "Cdn", "Run/Img", "Htm/d2401301701/Jvs/verto-min.js"],
        cwd=source,
    ).decode().split("\0")
    for name in filter(None, tracked):
        path = Path(name)
        folder = path.parent.as_posix()
        if path.name.lower() in ("config.js", "common.js"):
            continue
        if folder == "Cdn/天锐81" and re.fullmatch(r"d[0-9]+\.js", path.name):
            # Never put broker passwords on the public site.
            if re.search(r"(?i)\b(pswd|password|secret|token)\b", (source / path).read_text()):
                print(f"::warning::Skipped credential-bearing module config: {path.name}")
                continue
            dest = Path("Cdn") / path.name
        elif folder in ("Cdn/viewer图片预览", "Cdn/wangEditor编辑器",
                        "Cdn/js-web-screen-shot截图", "Cdn/popper浮动元素",
                        "Htm/d2401301701/Jvs") and path.suffix in (".js", ".css"):
            dest = Path("Cdn") / path.name
        elif folder in ("Cdn", "Cdn/material", "Cdn/editor") and path.suffix in (
            ".js", ".css", ".woff2", ".wasm"
        ):
            dest = path
        elif folder == "Run/Img" and path.suffix.lower() in (".png", ".jpg", ".gif", ".webp"):
            dest = path
        else:
            continue
        yield dest, source / path


def package(source, archive):
    work = source / "Run/Work"
    if not any((work / "Htm").glob("*/index.htm")):
        raise ValueError("No Work entry pages")
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(archive, "w:gz", compresslevel=3) as out:
        out.add(work, "Work")
        assets = dict(shared_files(source))
        loading = Path("Run/Img/G1.png")
        if loading not in assets:
            image = Path(tmp) / "G1.png"
            result = subprocess.run(["curl", "-fsS", "--max-time", "15", "--retry", "2",
                                     G1_URL, "-o", str(image)])
            if result.returncode == 0 and hashlib.sha256(image.read_bytes()).hexdigest() == G1_SHA256:
                assets[loading] = image
            else:
                print("::warning::No verified G1.png available. The 81 site must already have it.")
        for dest, path in assets.items():
            if path.is_symlink() or not path.is_file() or not path.stat().st_size:
                raise ValueError(f"Invalid shared file: {dest}")
            out.add(path, str(dest))
        print(f"Packaged Work and {len(assets)} shared assets")


if __name__ == "__main__":
    package(Path(sys.argv[1]), sys.argv[2])
