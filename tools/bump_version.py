"""Set the release version in pyproject.toml, plugin.json and marketplace.json.

Run:  .venv\\Scripts\\python.exe -m tools.bump_version 0.7.1
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(version: str) -> None:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        sys.exit("version must look like 1.2.3")
    py = ROOT / "pyproject.toml"
    text = py.read_text(encoding="utf-8")
    text, n = re.subn(r'(?m)^version = "[^"]+"', f'version = "{version}"', text, count=1)
    assert n == 1, "no version line in pyproject.toml"
    py.write_text(text, encoding="utf-8")

    plugin = ROOT / ".claude-plugin" / "plugin.json"
    data = json.loads(plugin.read_text(encoding="utf-8"))
    data["version"] = version
    plugin.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    market = ROOT / ".claude-plugin" / "marketplace.json"
    data = json.loads(market.read_text(encoding="utf-8"))
    for p in data["plugins"]:
        if p["name"] == "goldstein-press-indesign":
            p["version"] = version
    market.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"version {version}: pyproject.toml, plugin.json, marketplace.json")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
