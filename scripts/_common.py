"""Shared helpers for the demo scripts: resolve resource names from Terraform."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "terraform-outputs.json"


def load_outputs(config_path=None) -> dict:
    """Return {name: value} from `terraform output -json`.

    Order: explicit --config file -> ./terraform-outputs.json (what `make outputs`
    writes) -> run `terraform output -json` live. Returns {} if none work, so
    callers can still be driven entirely by CLI flags / environment variables.
    """
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    raw = None
    if path.is_file():
        raw = json.loads(path.read_text())
    else:
        try:
            out = subprocess.run(
                ["terraform", "output", "-json"], cwd=ROOT / "terraform",
                capture_output=True, text=True, check=True, timeout=60,
            )
            raw = json.loads(out.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            if config_path:
                sys.exit(f"[ERROR] Config file not found: {config_path}")
    if not raw:
        return {}
    return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in raw.items()}


def pick(cli_value, outputs: dict, output_key: str, env_key: str = None, default=None):
    """CLI flag > env var > terraform output > default."""
    if cli_value:
        return cli_value
    if env_key and os.getenv(env_key):
        return os.getenv(env_key)
    return outputs.get(output_key) or default


def require(**named):
    missing = [f"--{k.replace('_', '-')}" for k, v in named.items() if not v]
    if missing:
        sys.exit(
            f"[ERROR] Missing: {', '.join(missing)}\n"
            "  Run `make outputs` (writes terraform-outputs.json) or pass the flags explicitly."
        )
