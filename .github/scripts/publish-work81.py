"""Publish a staged S2Work build on 81. Run on the server with Python 3."""
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path


def unpack(archive, stage):
    # Extract ordinary files only, with deployable modes regardless of the runner's umask.
    with tarfile.open(archive, "r:gz") as bundle:
        for item in bundle:
            path = Path(item.name)
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise ValueError(f"Invalid archive path: {path}")
            if path.parts[0] not in ("Work", "Cdn") and path.parts[:2] != ("Run", "Img"):
                raise ValueError(f"Unexpected deployment path: {path}")
            if path.as_posix().lower() == "cdn/config.js":
                raise ValueError("The 81 config.js must never be packaged")
            if item.isdir():
                continue
            if not item.isfile():
                raise ValueError(f"Unexpected archive member: {path}")
            dest = stage / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(item) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def require_file(path):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing or invalid file: {path}")


def check_entries(work):
    pages = list((work / "Htm").glob("*/index.htm"))
    if not pages or not (work / "Img").is_dir():
        raise ValueError("Incomplete Work build")
    for page in pages:
        refs = re.findall(r"""\.\./\.\./\.\./Work/(Res/[^"'?]+)""", page.read_text())
        if not refs:
            raise ValueError(f"No Work resources referenced by {page}")
        for ref in refs:
            require_file(work / ref)
    return pages


def add_missing(stage, site, added):
    for folder in ("Cdn", "Run/Img"):
        for src in sorted((stage / folder).rglob("*")):
            if not src.is_file():
                continue
            dest = site / src.relative_to(stage)
            if dest.resolve() != dest:
                raise ValueError(f"Refusing symlink: {dest}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                # Same filesystem. link() cannot overwrite a file created concurrently.
                os.link(src, dest)
                added.append(dest)
            except FileExistsError:
                require_file(dest)


def report_missing(site, pages):
    modules = set()
    for page in pages:
        html = page.read_text()
        modules.update(re.findall(r"Cdn/(d[0-9]+\.js)", html))
        if re.search(r"""Cdn/["']\s*\+\s*uArr""", html):
            modules.add(page.parent.name + ".js")
    missing = sorted(name for name in modules if not (site / "Cdn" / name).is_file())
    if missing:
        print("::warning::Missing 81 module configs under Cdn/: " + ", ".join(missing))
    icons = [f"G{i}.png" for i in range(1000, 1100) if not (site / f"Run/Img/G{i}.png").is_file()]
    if icons:
        print(f"::warning::{len(icons)} missing Run/Img icons: " + ", ".join(icons))


def publish(root, archive):
    os.umask(0o022)
    site = root.resolve() / "Page"
    config = site / "Cdn/config.js"
    live = site / "Work"
    require_file(config)
    original = config.read_bytes()
    if live.is_symlink() or (live.exists() and not live.is_dir()):
        raise ValueError(f"Unexpected Work path: {live}")
    # Stage beside Page so the backup and temporary files are outside the web root.
    release = Path(tempfile.mkdtemp(prefix="work81-", dir=str(root)))
    previous = release / "previous"
    added = []
    switched = False
    try:
        with tempfile.TemporaryDirectory(dir=str(release)) as tmp:
            stage = Path(tmp)
            unpack(archive, stage)
            pages = check_entries(stage / "Work")
            add_missing(stage, site, added)
            require_file(site / "Run/Img/G1.png")
            report_missing(site, pages)
            (release / "added.txt").write_text("".join(f"{p.relative_to(site)}\n" for p in added))
            if live.exists():
                live.rename(previous)
            (stage / "Work").rename(live)
            switched = True
            if config.read_bytes() != original or len(check_entries(live)) != len(pages):
                raise ValueError("Deployment verification failed")
            print(f"Verified {len(pages)} entries, added {len(added)} shared files, config.js unchanged")
            print(f"Release: {release}")
    except BaseException:
        if switched:
            live.rename(release / "failed")
        if previous.exists():
            previous.rename(live)
        for path in reversed(added):
            path.unlink()
        raise


if __name__ == "__main__":
    publish(Path(sys.argv[1]), sys.argv[2])
