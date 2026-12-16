"""
Credential loading and management utilities.

Provides functions for:
- Loading credentials from credentials.env files
- Generating Confluent Cloud API keys via CLI
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

from dotenv import dotenv_values

from . import processes


def load_or_create_credentials_file(root: Path) -> Tuple[Path, Dict[str, str]]:
    """
    Load existing credentials.env or create from example.

    Args:
        root: Project root directory

    Returns:
        Tuple of (credentials file path, credentials dictionary)
    """
    creds_file = root / "credentials.env"
    example_file = root / "credentials.env.example"

    if creds_file.exists():
        return creds_file, dotenv_values(creds_file)

    if example_file.exists():
        shutil.copy(example_file, creds_file)
        example_file.unlink()
        print(f"\nCreated {creds_file} from example template.")
    else:
        creds_file.touch()
        print(f"\nCreated new {creds_file}.")

    return creds_file, {}


DEPLOY_KEY_SUFFIX = (
    " deploy key"  # destroy deletes only keys whose description ends with this
)


def generate_confluent_api_keys(
    prefix: str = "streaming-agents",
) -> Tuple[Optional[str], Optional[str]]:
    """Create a Cloud API key owned by the user signed in to the Confluent CLI.

    No service account: the previous one-per-run OrganizationAdmin service account and
    its key were never deleted. The user's own key carries their rights, deploy reuses
    it, and destroy deletes it. Returns (api_key, api_secret), or (None, None).
    """
    result = subprocess.run(
        [
            processes.exe("confluent"),
            "api-key",
            "create",
            "--resource",
            "cloud",
            "--description",
            f"{prefix}{DEPLOY_KEY_SUFFIX}",
            "-o",
            "json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        if "api keys per user" in result.stderr.lower():  # Confluent allows 10 per user
            sys.exit(
                "You have the most Confluent Cloud API keys allowed. Delete one you no "
                "longer use, then rerun `uv run deploy`:\n"
                "  confluent api-key list --current-user\n"
                "  confluent api-key delete <key>"
            )
        print(f"Error creating the API key: {result.stderr.strip()}")
        return None, None
    try:
        key = json.loads(
            result.stdout[result.stdout.index("{") :]
        )  # a notice can come first
    except ValueError:
        print("Error: couldn't read the new API key from the Confluent CLI.")
        return None, None
    print("✓ API key created")
    return key.get("api_key"), key.get("api_secret")


def key_in_signed_in_account(key: str) -> bool:
    """Whether the signed-in Confluent account can see this API key.

    Only "forbidden" or "not found" means it can't. Any other failure (a network blip)
    stops deploy: replacing the key then would leave the old one behind.
    """
    try:
        result = subprocess.run(
            [processes.exe("confluent"), "api-key", "describe", key, "-o", "json"],
            capture_output=True,
            text=True,
            timeout=60,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        sys.exit(
            f"Couldn't check your saved API key ({exc}). Check your connection and rerun."
        )
    if result.returncode == 0:
        return True
    error = (result.stderr or "").strip()
    if any(w in error.lower() for w in ("forbidden", "not found", "does not exist")):
        return False
    first_line = error.splitlines()[0] if error else f"exit code {result.returncode}"
    sys.exit(
        f"Couldn't check your saved API key ({first_line}). Check your connection and rerun."
    )


def cloud_api_key(creds: Dict[str, str]) -> Tuple[str, str]:
    """The saved Cloud API key if the signed-in account can see it, else a new one.

    Asks for an existing OrganizationAdmin key only when creating one fails.
    """
    from .ui import prompt_with_default

    key = (creds.get("TF_VAR_confluent_cloud_api_key") or "").strip()
    secret = (creds.get("TF_VAR_confluent_cloud_api_secret") or "").strip()
    if key and secret:
        if key_in_signed_in_account(key):
            print("✓ Using your saved API key")
            return key, secret
        print(
            f"Your saved API key {key} isn't in this Confluent account; creating a new one."
        )
    key, secret = generate_confluent_api_keys()
    if key and secret:
        return key, secret
    print("✗ Could not create an API key; enter an existing OrganizationAdmin key.")
    return (
        prompt_with_default("Confluent Cloud API Key", ""),
        prompt_with_default("Confluent Cloud API Secret", "", secret=True),
    )
