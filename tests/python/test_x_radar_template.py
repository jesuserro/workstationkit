"""X radar template: opt-in, read-only scopes, no personal values."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "docs/examples/x-radar"
GUIDE = ROOT / "docs/X_RADAR.md"


def test_template_has_exact_endpoint_scopes_and_no_personal_values():
    assert json.loads((TEMPLATE / "mcp.json").read_text()) == {
        "mcpServers": {
            "x-radar-readonly": {
                "url": "https://api.x.com/mcp",
                "auth": {
                    "CLIENT_ID": "REPLACE_WITH_PUBLIC_CLIENT_ID",
                    "scopes": ["tweet.read", "users.read", "bookmark.read", "offline.access"],
                },
            }
        }
    }


def test_radar_is_not_in_global_or_repository_mcp_config():
    configs = [ROOT / "ai/assets/mcps/MANIFEST.yaml", *(ROOT / "config/home").iterdir()]
    configs.append(ROOT / ".cursor/mcp.json")
    for path in configs:
        if path.is_file():
            assert "api.x.com" not in path.read_text(), path


def test_guide_installs_every_template_file_and_names_no_write_scope():
    guide = GUIDE.read_text()
    for path in TEMPLATE.iterdir():
        assert f"docs/examples/x-radar/{path.name}" in guide
    text = guide + "".join(path.read_text() for path in TEMPLATE.iterdir())
    assert not re.search(r"\b[a-z]+\.write\b", text)
