"""Plugin launcher for the Goldstein Press InDesign MCP server.

Claude starts this with `py -3 launch.py`. On first run, and whenever the plugin's
code changes (an update), it builds a private virtual environment with the server
installed, then runs the server over stdio. Nothing is ever written to stdout
except by the server itself, because stdout carries the MCP protocol.

`py -3 launch.py --prepare` only builds the environment (used by the plugin's
SessionStart hook, so the first MCP start doesn't time out while installing).
"""

from __future__ import annotations

import hashlib
import msvcrt
import os
import shutil
import subprocess
import sys
import tempfile
import time
import venv
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 11)


def log(msg: str) -> None:
    print(f"[goldstein-press-indesign] {msg}", file=sys.stderr, flush=True)


def fingerprint() -> str:
    """Changes whenever the server's code or dependencies change."""
    h = hashlib.sha256()
    files = [ROOT / "pyproject.toml", *sorted((ROOT / "indesign_mcp").rglob("*.py")),
             *sorted((ROOT / "indesign_mcp" / "jsx").glob("*.jsx"))]
    for f in files:
        h.update(f.relative_to(ROOT).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def data_dir() -> Path:
    base = os.environ.get("CLAUDE_PLUGIN_DATA")
    return Path(base) if base else Path.home() / ".cache" / "goldstein-press-indesign"


def env_python(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ensure_env() -> Path:
    if sys.version_info < MIN_PYTHON:
        log(f"needs Python {'.'.join(map(str, MIN_PYTHON))} or later; this is {sys.version.split()[0]}")
        sys.exit(1)
    stamp = fingerprint()
    base = data_dir()
    env = base / f"env-{stamp}"
    ready = env / ".ready"
    if ready.exists():
        return env_python(env)

    base.mkdir(parents=True, exist_ok=True)
    with setup_lock(base / ".setup-lock", ready):
        return build_env(base, env, ready, stamp)


@contextmanager
def setup_lock(path: Path, ready: Path):
    """One setup at a time. The operating system holds the lock, so it is released when its
    owner ends, however it ends (Claude stops a server that takes too long to start).
    The file itself stays behind and means nothing by being there."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    locked = False
    try:
        deadline = time.time() + 600
        while not ready.exists():      # another Claude session may be installing right now
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                locked = True
                break
            except OSError:
                if time.time() > deadline:
                    log("timed out waiting for another install to finish")
                    sys.exit(1)
                time.sleep(1)
        yield
    finally:
        if locked:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)


def build_env(base: Path, env: Path, ready: Path, stamp: str) -> Path:
    if ready.exists():
        return env_python(env)
    log("setting up the InDesign server (first run or after an update; about a minute)...")
    shutil.rmtree(env, ignore_errors=True)
    venv.EnvBuilder(with_pip=True).create(env)
    py = env_python(env)
    # pip's output goes to stderr: stdout is reserved for the MCP protocol
    # Build from a private copy: pip writes build/ and egg-info beside the source, and
    # two setups sharing the plugin folder (two apps starting after an update) collide.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        shutil.copy(ROOT / "pyproject.toml", tmp)
        shutil.copytree(ROOT / "indesign_mcp", Path(tmp) / "indesign_mcp",
                        ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", tmp],
                       check=True, stdout=sys.stderr, stderr=sys.stderr)
    ready.write_text(stamp)
    for old in base.glob("env-*"):          # drop environments from earlier versions
        if old != env:
            shutil.rmtree(old, ignore_errors=True)
    log("ready")
    return py


def main() -> None:
    py = ensure_env()
    if "--prepare" in sys.argv:
        return
    code = "from indesign_mcp.server import main; main()"
    sys.exit(subprocess.call([str(py), "-c", code]))


if __name__ == "__main__":
    main()
