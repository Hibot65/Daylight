"""Read the same release version Home Assistant uses, with no YAML dependency."""
import re
from pathlib import Path

_manifest = Path(__file__).with_name("config.yaml").read_text(encoding="utf-8")
_match = re.search(r'^version: *"([0-9]+\.[0-9]+\.[0-9]+)" *$', _manifest, re.M)
if not _match:
    raise RuntimeError("Missing or invalid Daylight release version in config.yaml")
VERSION = _match.group(1)
