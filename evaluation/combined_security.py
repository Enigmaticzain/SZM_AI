"""Offline compatibility check against the pinned reviewed security patch, in an isolated worktree."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SECURITY = "abaf8b1d0f5f913f1dea6d879adcf9a2999851df"
BASE = "c20b31108c1f391883ab7baaf2bfb444311dbb68"


def replay():
    def git(*args, cwd=ROOT):
        return subprocess.check_output(["git", *args], cwd=cwd)
    git("cat-file", "-e", SECURITY+"^{commit}")
    print("Combined checkout", git("rev-parse", "HEAD").decode().strip(), SECURITY, flush=True)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "combined"
        git("worktree", "add", "--detach", str(path), "HEAD")
        try:
            patch = git("diff", "--binary", BASE, SECURITY)
            subprocess.run(["git", "apply", "--index", "-"], cwd=path, check=True, input=patch)
            for args in (["scripts/security/security_check.py", "scan", "--fail-on", "error"],
                         ["-m", "unittest", "discover", "-s", "tests/security", "-q"],
                         ["-m", "unittest", "discover", "-s", "tests", "-q"],
                         ["scripts/test_desktop_engineering.py"]):
                subprocess.run([sys.executable, *args], cwd=path, check=True)
        finally:
            git("worktree", "remove", "--force", str(path))


if __name__ == "__main__":
    replay()
