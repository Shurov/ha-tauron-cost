"""Verify the Tauron Cost source package and its release version."""

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "tauron_cost"
MINIMUM_HA = "2025.8.0"  # Match the minimum-version CI job.


def validate(expected_tag: str) -> str:
    """Return the version if HACS can locate the integration in the source tree."""
    components = ROOT / "custom_components"
    integration = components / DOMAIN
    if {path.name for path in components.iterdir() if path.is_dir()} != {DOMAIN}:
        raise ValueError(f"Expected a single integration under custom_components/{DOMAIN}")
    if not (integration / "__init__.py").is_file():
        raise ValueError("Integration entry point is missing")

    manifest = json.loads((integration / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    if manifest["domain"] != DOMAIN or hacs["name"] != manifest["name"]:
        raise ValueError("Integration domain or HACS display name does not match")
    if hacs.get("homeassistant") != MINIMUM_HA:
        raise ValueError(f"HACS minimum Home Assistant version must match CI ({MINIMUM_HA})")
    if hacs.get("content_in_root") or hacs.get("zip_release") or hacs.get("filename"):
        raise ValueError("HACS releases must use custom_components from the source archive")

    version = manifest["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", version):
        raise ValueError("Manifest version must be numeric, with an optional fork revision")
    if expected_tag and expected_tag != f"v{version}":
        raise ValueError(f"Manifest version {version} does not match tag {expected_tag}")
    return version


if __name__ == "__main__":
    try:
        version = validate(sys.argv[1] if len(sys.argv) > 1 else "")
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"HACS source validation failed: {error}")
    print(f"HACS source package is ready for v{version}")
