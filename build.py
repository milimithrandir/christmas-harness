"""Build a reproducible stdlib-only zipapp for an isolated Python 3.10+ runtime."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo


def build(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).parent
    with ZipFile(path, "w") as archive:
        for name in ("actions.py", "atif.py", "callers.py", "christmas.py", "exact.py"):
            archive.writestr(ZipInfo(name), (root / name).read_bytes())
        archive.writestr(ZipInfo("__main__.py"), "from christmas import main\nraise SystemExit(main())\n")
    return sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    target = Path("dist/christmas.pyz")
    print(build(target), target)
