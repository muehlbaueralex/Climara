"""Version must agree everywhere, changelogs must be identical."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def grab(path, pattern):
    match = re.search(pattern, (ROOT / path).read_text(), re.MULTILINE)
    return match.group(1) if match else None


versions = {
    "climara/config.yaml": grab("climara/config.yaml", r'^version:\s*"?([^"\n]+)"?'),
    "climara/pyproject.toml": grab("climara/pyproject.toml", r'^version = "([^"]+)"'),
    "climara/Dockerfile": grab("climara/Dockerfile", r'io\.hass\.version="([^"]+)"'),
    "climara/frontend/package.json": grab(
        "climara/frontend/package.json", r'"version": "([^"]+)"'
    ),
    "CHANGELOG.md": grab("CHANGELOG.md", r"^## ([0-9.]+)"),
    "climara/CHANGELOG.md": grab("climara/CHANGELOG.md", r"^## ([0-9.]+)"),
}
unique = set(versions.values())
ok = len(unique) == 1 and None not in unique
if (ROOT / "CHANGELOG.md").read_text() != (ROOT / "climara/CHANGELOG.md").read_text():
    print("CHANGELOG.md and climara/CHANGELOG.md differ")
    ok = False
for path, version in versions.items():
    print(f"{path}: {version}")
sys.exit(0 if ok else 1)
