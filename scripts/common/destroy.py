#!/usr/bin/env python3
"""
Simple destruction script for Confluent streaming agents quickstart.
Uses credentials from credentials.env for destruction via Terraform.
"""

import argparse
import base64
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

from dotenv import dotenv_values, unset_key

from . import processes
from .credentials import DEPLOY_KEY_SUFFIX, load_or_create_credentials_file
from .login_checks import _cli_json, confluent_logout, ensure_confluent_login
from .terraform import get_project_root
from .terraform_runner import run_terraform_destroy
from .ui import prompt_yes_no
from .walkthrough import EMAIL_PLACEHOLDER, replace_email

API_KEY, API_SECRET = (
    "TF_VAR_confluent_cloud_api_key",
    "TF_VAR_confluent_cloud_api_secret",
)
IAM_API_KEYS = "https://api.confluent.cloud/iam/v2/api-keys/"


def cleanup_terraform_artifacts(env_path: Path) -> None:
    """
    Remove all terraform artifacts from a directory after successful destroy.

    Removes:
    - *.tfstate* files
    - *.tfvars* files
    - .terraform/ directory
    - .terraform.lock.hcl file
    - FLINK_SQL_COMMANDS.md (auto-generated summary)
    - mcp_commands.txt (legacy file)

    Does NOT remove credentials.env (which is in project root, not env directories).

    Args:
        env_path: Path to terraform environment directory
    """
    try:
        # Remove all .tfstate files (including backups)
        for tfstate_file in env_path.glob("*.tfstate*"):
            tfstate_file.unlink()

        # Remove all .tfvars files (including backups)
        for tfvars_file in env_path.glob("*.tfvars*"):
            tfvars_file.unlink()

        # Remove .terraform directory
        terraform_dir = env_path / ".terraform"
        if terraform_dir.exists():
            shutil.rmtree(terraform_dir)

        # Remove .terraform.lock.hcl file
        lock_file = env_path / ".terraform.lock.hcl"
        if lock_file.exists():
            lock_file.unlink()

        # Remove auto-generated Flink SQL summary file
        flink_sql_summary = env_path / "FLINK_SQL_COMMANDS.md"
        if flink_sql_summary.exists():
            flink_sql_summary.unlink()

        # Remove legacy mcp_commands.txt file
        mcp_commands = env_path / "mcp_commands.txt"
        if mcp_commands.exists():
            mcp_commands.unlink()

    except Exception as e:
        # Silently continue if cleanup fails - destroy was successful
        pass


def _cleanup_mcp(root: Path) -> None:
    """Remove MCP server config and registration if MCP was installed."""
    mcp_env = root / "terraform" / "core" / "confluent-mcp.env"
    node_modules = root / "node_modules" / "@confluentinc" / "mcp-confluent"

    if not mcp_env.exists() and not node_modules.exists():
        return

    try:
        if mcp_env.exists():
            mcp_env.unlink()

        subprocess.run(
            ["claude", "mcp", "remove", "confluent-cloud-mcp-server", "-s", "local"],
            capture_output=True,
        )

        # Removes the entire node_modules/ tree — assumes @confluentinc/mcp-confluent
        # is the only npm package installed in this project root.
        node_modules_root = root / "node_modules"
        if node_modules_root.exists():
            shutil.rmtree(node_modules_root)

        package_lock = root / "package-lock.json"
        if package_lock.exists():
            package_lock.unlink()

        print("✓ Removed MCP server config and registration")
    except Exception as e:
        print(f"⚠ MCP cleanup failed: {e}")


def _restore_lab1_walkthrough_placeholders(root: Path) -> None:
    """Restore LAB1-Walkthrough.md email and Flink URL placeholders on destroy."""
    walkthrough_path = root / "LAB1-Walkthrough.md"
    if not walkthrough_path.exists():
        return
    try:
        content = walkthrough_path.read_text(encoding="utf-8")
        updated = replace_email(content, EMAIL_PLACEHOLDER)
        updated = re.sub(
            r"\[SQL Workspace\]\(https://confluent\.cloud/environments/[^)]+/flink\)",
            "[SQL Workspace](https://confluent.cloud/go/flink)",
            updated,
        )
        if updated != content:
            walkthrough_path.write_text(updated, encoding="utf-8")
            print("✓ Restored placeholders in LAB1-Walkthrough.md")
    except Exception:
        pass


def _iam_api_key(method: str, key: str, secret: str) -> Tuple[Optional[int], dict]:
    """Call Confluent's IAM API on this key, authenticated as the key itself. (status, body); None if unreachable."""
    request = urllib.request.Request(
        IAM_API_KEYS + urllib.parse.quote(key),
        method=method,
        headers={
            "Authorization": "Basic "
            + base64.b64encode(f"{key}:{secret}".encode()).decode()
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError, http.client.HTTPException):
        return None, {}


def _edit_env(creds_file: Path, names) -> bool:
    """Remove keys from credentials.env, retrying a file another program holds open (Windows)."""
    for attempt in range(3):
        try:
            present = dotenv_values(str(creds_file)) if creds_file.exists() else {}
            for name in names:
                if name in present:
                    unset_key(str(creds_file), name)
            return True
        except OSError:
            time.sleep(0.5 * (attempt + 1))
    print(
        f"⚠ credentials.env is busy (another program has it open). Remove these lines: {', '.join(names)}"
    )
    return False


def _forget_deploy_key(creds_file: Path) -> None:
    print("✓ Deleted the deploy API key")
    _edit_env(creds_file, (API_KEY, API_SECRET))


def delete_deploy_key(creds_file: Path) -> None:
    """Delete the Cloud API key deploy created, once Terraform is done with it.

    Confluent allows 10 keys per user. A key the user typed in (description not ending
    in " deploy key") is kept. The key deletes itself through Confluent's API, so it
    doesn't matter which account the CLI is signed in to; if that fails, the CLI tries.
    """
    saved = dotenv_values(str(creds_file)) if creds_file.exists() else {}
    key = (saved.get(API_KEY) or "").strip()
    secret = (saved.get(API_SECRET) or "").strip()
    if not key:
        return
    status, body = _iam_api_key("GET", key, secret) if secret else (None, {})
    if status == 200:
        description = str((body.get("spec") or {}).get("description", ""))
        if not description.endswith(DEPLOY_KEY_SUFFIX):
            return
        if _iam_api_key("DELETE", key, secret)[0] in (200, 202, 204):
            _forget_deploy_key(creds_file)
            return
    described = _cli_json("api-key", "describe", key)
    if isinstance(described, list):
        described = described[0] if described else None
    if not isinstance(described, dict):
        print(
            f"⚠ Couldn't check the deploy API key {key}. If it's still there, delete it "
            f"with `confluent api-key delete {key}`."
        )
        return
    if not str(described.get("description", "")).endswith(DEPLOY_KEY_SUFFIX):
        return
    result = subprocess.run(
        [processes.exe("confluent"), "api-key", "delete", key, "--force"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        print(
            f"⚠ Couldn't delete the deploy API key {key}. Delete it with `confluent api-key delete {key}`."
        )
        return
    _forget_deploy_key(creds_file)


def main():
    """Main entry point for destroy."""
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description="Destroy deployed Confluent streaming agents resources"
    )
    parser.add_argument(
        "--testing",
        action="store_true",
        help="Non-interactive mode: load from credentials.env, skip all prompts (for CI test runs)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force-clean local state files even if terraform destroy fails (use when resources are already gone)",
    )
    args = parser.parse_args()

    print("=== Simple Destroy Tool ===\n")
    if args.testing:
        print("Running in TESTING mode (non-interactive)\n")

    root = get_project_root()
    print(f"Project root: {root}")

    # TESTING MODE: Load from credentials.env and skip prompts
    if args.testing:
        creds_file = root / "credentials.env"
        if not creds_file.exists():
            print("Error: credentials.env not found.")
            sys.exit(1)

        creds = dotenv_values(str(creds_file))
        envs_to_destroy = [
            "lab4-pubsec-fraud-agents",
            "lab3-agentic-fleet-management",
            "lab2-vector-search",
            "lab1-tool-calling",
            "core",
        ]

        for key, value in creds.items():
            if value:
                os.environ[key] = value

        print(f"✓ Destroying all resources")
        print(f"  Environments: {', '.join(envs_to_destroy)}")
        print()

    # INTERACTIVE MODE: Original flow
    else:
        # Step 0: Ensure Confluent CLI login
        env_creds = dotenv_values(str(root / "credentials.env"))
        ensure_confluent_login(env_creds, root / "credentials.env", interactive=True)
        print("✓ Confluent CLI logged in")

        # Step 2: Always destroy all environments
        envs_to_destroy = [
            "lab4-pubsec-fraud-agents",
            "lab3-agentic-fleet-management",
            "lab2-vector-search",
            "lab1-tool-calling",
            "core",
        ]
        print(f"✓ Will destroy all environments: {', '.join(envs_to_destroy)}")

        # Load credentials file
        creds_file, creds = load_or_create_credentials_file(root)

        # Step 3: Load credentials into environment
        for key, value in creds.items():
            if value:
                os.environ[key] = value

        # Step 4: Show summary and confirm
        print("\n--- Destroy Summary ---")
        print(f"Destroying: {', '.join(envs_to_destroy)}")
        print(
            "\n⚠️  WARNING: This will permanently destroy all resources in the selected environments!"
        )

        confirm = input("\nAre you sure you want to proceed? (y/n): ").strip().lower()
        if confirm != "y":
            print("Destroy cancelled.")
            sys.exit(0)

    # Step 5: Destroy environments
    print("\n=== Starting Destroy ===")
    for env in envs_to_destroy:
        env_path = root / "terraform" / env
        if not env_path.exists():
            print(f"⊘ Skipping {env}: directory does not exist")
            continue

        # Check if terraform state exists (indicates it was deployed)
        state_file = env_path / "terraform.tfstate"
        if not state_file.exists():
            print(f"⊘ Skipping {env}: no terraform state found (never deployed)")
            continue

        print(f"\n→ Destroying {env}...")
        if run_terraform_destroy(env_path):
            cleanup_terraform_artifacts(env_path)
        elif args.force:
            print(f"  ⚠ Destroy failed but --force set: cleaning local state for {env}")
            cleanup_terraform_artifacts(env_path)
        else:
            # Destroying core after a failed lab destroy deletes the environment
            # underneath the lab's state, so the next deploy fails with 401s.
            print(
                f"\n✗ Destroy failed at {env}. Stopping so later environments keep their state. "
                "Fix the error and rerun, or use --force to clean local state anyway."
            )
            sys.exit(1)

    _cleanup_mcp(root)
    _restore_lab1_walkthrough_placeholders(root)

    creds_file = root / "credentials.env"
    if not args.testing:  # bots keep their key for the next --testing run
        delete_deploy_key(creds_file)

    print("\n✓ Destroy process completed!")

    # Asked last so a failed destroy never costs the user the keys they need to rerun it.
    if not args.testing and creds_file.exists():
        print()
        if prompt_yes_no(
            "Also sign out of Confluent Cloud and delete credentials.env?",
            default=False,
        ):
            confluent_logout()
            creds_file.unlink()
            print("✓ Signed out and deleted credentials.env")
        else:
            print("Kept credentials.env")


if __name__ == "__main__":
    main()
