"""Build goldstein-press-indesign.mcpb, a Claude Desktop Extension for the Chat tab.

The extension is a thin wrapper: it runs this project's own virtual environment,
so server updates take effect after restarting Claude, with no reinstall. Rebuild
(and reinstall) only when tools are added or renamed, so the listing stays current.

Run:  .venv\\Scripts\\python.exe -m mcpb.build
"""

import asyncio
import json
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "goldstein-press-indesign.mcpb"

SHIM = '''"""Entry point for the Claude Desktop Extension: runs the installed indesign-mcp server."""
from indesign_mcp.server import main

main()
'''


async def tools() -> list[dict]:
    from indesign_mcp import server
    return [{"name": t.name, "description": (t.description or "").strip().split("\n")[0]}
            for t in await server.mcp.list_tools()]


def manifest(tool_list: list[dict]) -> dict:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return {
        "manifest_version": "0.2",
        "name": "goldstein-press-indesign",
        "display_name": "Goldstein Press InDesign",
        "version": project["version"],
        "description": "Drive Adobe InDesign on this PC: text, styles, layout, books, Word import, "
                       "tables of contents, and Hebrew-safe proofing and audits.",
        "long_description": "Local connector for Goldstein Press. Reads, edits, styles, lays out and proofs "
                            "InDesign documents that mix English with Hebrew (nikkud and te'amim), through "
                            "InDesign's own scripting. Runs on this Windows PC only and needs InDesign installed "
                            "and the indesign-mcp project set up (see its README).",
        "author": {"name": "Goldstein Press"},
        "server": {
            "type": "python",
            "entry_point": "server/main.py",
            "mcp_config": {
                "command": "${user_config.project_dir}/.venv/Scripts/python.exe",
                "args": ["${__dirname}/server/main.py"],
                "env": {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            },
        },
        "user_config": {
            "project_dir": {
                "type": "directory",
                "title": "indesign-mcp project folder",
                "description": "The folder holding the indesign-mcp project and its .venv",
                "required": True,
                "default": str(ROOT).replace("\\", "/"),
            }
        },
        "tools": tool_list,
        "keywords": ["indesign", "hebrew", "typesetting", "proofing", "layout"],
        "compatibility": {"platforms": ["win32"], "runtimes": {"python": ">=3.12"}},
    }


def build() -> Path:
    tool_list = asyncio.run(tools())
    m = manifest(tool_list)
    OUT.unlink(missing_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(m, indent=2, ensure_ascii=False))
        z.writestr("server/main.py", SHIM)
    print(f"{OUT.name}: version {m['version']}, {len(tool_list)} tools")
    return OUT


if __name__ == "__main__":
    build()
