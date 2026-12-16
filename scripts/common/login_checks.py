"""
Confluent Cloud login for deploy, destroy, and the lab scripts.

The password is never written to credentials.env: `confluent login --save` keeps an
encrypted copy in the CLI's config (and the macOS keychain) and signs in again on its
own when the session expires.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

from dotenv import dotenv_values, unset_key

from . import processes
from .ui import discard_typeahead, prompt_secret

# Read for bots (--testing/--automated) and older checkouts; never written.
SAVED_LOGIN = ("CONFLUENT_EMAIL", "CONFLUENT_PASSWORD")


def check_confluent_login() -> bool:
    """True if the Confluent CLI is signed in."""
    try:
        result = subprocess.run(
            [processes.exe("confluent"), "environment", "list"],
            capture_output=True,
            text=True,
            check=True,
            encoding="utf-8",
            errors="replace",
        )
        return result.returncode == 0
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def _run_login(email: str, password: str) -> subprocess.CompletedProcess:
    """Run `confluent login --save` with the credentials in env vars, never on argv or stdin."""
    env = {
        **os.environ,
        "CONFLUENT_CLOUD_EMAIL": email,
        "CONFLUENT_CLOUD_PASSWORD": password,
    }
    return subprocess.run(
        [processes.exe("confluent"), "login", "--save"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        env=env,
        encoding="utf-8",
        errors="replace",
    )


def attempt_confluent_auto_login(creds: dict) -> bool:
    """Sign in with CONFLUENT_EMAIL / CONFLUENT_PASSWORD from creds, if both are set."""
    email = creds.get("CONFLUENT_EMAIL")
    password = creds.get("CONFLUENT_PASSWORD")
    if not email or not password:
        return False
    result = _run_login(email, password)
    if result.returncode != 0:
        print(f"  Auto-login failed (exit {result.returncode}):")
        if result.stderr.strip():
            print(f"  {result.stderr.strip()}")
        if result.stdout.strip():
            print(f"  {result.stdout.strip()}")
        return False
    return check_confluent_login()


def _attempt_login_quiet(email: str, password: str) -> bool:
    """Attempt Confluent login without printing error output. Returns True on success."""
    result = _run_login(email, password)
    if result.returncode != 0:
        return False
    return check_confluent_login()


def sso_login() -> bool:
    """Sign in with Google or SSO through `confluent login --no-browser --save`.

    `--no-browser` prints a URL to open on any machine and prompts for the code
    it returns, so it also works on a headless VM. `--save` stores the SSO refresh
    token so later runs re-authenticate without asking again. Output is not
    captured: the CLI needs the terminal to show the URL and read the code.
    """
    try:
        subprocess.run(
            [processes.exe("confluent"), "login", "--no-browser", "--save"],
            check=False,
        )
    except FileNotFoundError:
        print("  The Confluent CLI is not installed.")
        return False
    return check_confluent_login()


def prompt_login() -> bool:
    """Ask for the Confluent Cloud login and sign the CLI in with it. True once signed in."""
    print(
        "\nSign in with your Confluent Cloud email and password, "
        "or the workshop login you were given."
    )
    print("Sign in with Google or SSO instead? Press Enter.")
    for attempt in range(3):
        discard_typeahead()
        email = input("  Confluent Cloud email: ").strip()
        if not email:
            return sso_login()
        password = prompt_secret("  Confluent Cloud password: ")
        if _attempt_login_quiet(email, password):
            print("  ✓ Signed in.")
            return True
        remaining = 2 - attempt
        if remaining:
            tries = "try" if remaining == 1 else "tries"
            print(f"  Wrong email or password. {remaining} {tries} left.")
    return False


def forget_saved_login(creds_file, creds: dict) -> None:
    """Remove a Confluent password an older deploy saved in credentials.env, once the CLI is signed in.

    The CLI keeps its own encrypted copy, so the plain-text one only exposes the
    password on shared machines.
    """
    present = [key for key in SAVED_LOGIN if creds.get(key)]
    if not present or not creds_file or not Path(creds_file).exists():
        return
    try:
        for key in present:
            unset_key(str(creds_file), key)
    except (
        OSError
    ):  # Windows: a sync client holding the file open; the next run tries again
        return
    for key in present:
        creds.pop(key, None)
    print(
        "✓ Removed your Confluent password from credentials.env. "
        "The Confluent CLI keeps its own encrypted copy."
    )


def _ask(creds: dict) -> bool:
    if creds.get("CONFLUENT_EMAIL"):
        print("\nThe Confluent Cloud login saved in credentials.env no longer works.")
    return prompt_login()


def ensure_confluent_login(
    creds: Optional[dict] = None, creds_file=None, interactive: bool = False
) -> None:
    """Check CLI login → auto-login from a saved login → (interactive) ask → exit(1).

    With interactive=True and a creds_file, a plain-text password left in
    credentials.env by an older deploy is removed once the CLI is signed in.
    """
    if creds is None:
        creds = dotenv_values(
            str(Path(__file__).parent.parent.parent / "credentials.env")
        )
    if (
        check_confluent_login()
        or attempt_confluent_auto_login(creds)
        or (interactive and sys.stdin.isatty() and _ask(creds))
    ):
        if interactive and creds_file:
            forget_saved_login(creds_file, creds)
        return
    print(
        "\n✗ Not signed in to Confluent Cloud. "
        "Run `confluent login`, then run this command again."
    )
    sys.exit(1)


def _cli_json(*args: str):
    """A Confluent CLI command's JSON output, or None if it fails."""
    try:
        result = subprocess.run(
            [processes.exe("confluent"), *args, "-o", "json"],
            capture_output=True,
            text=True,
            timeout=60,
            encoding="utf-8",
            errors="replace",
        )
        starts = [
            i for i in (result.stdout.find("{"), result.stdout.find("[")) if i >= 0
        ]
        if result.returncode != 0 or not starts:
            return None
        return json.loads(
            result.stdout[min(starts) :]
        )  # the CLI can print a notice first
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def signed_in_email() -> str:
    """The email the Confluent CLI is signed in with (from its context name), or ""."""
    context = _cli_json("context", "describe")
    name = context.get("name", "") if isinstance(context, dict) else ""
    match = re.fullmatch(r"login-(.+@.+?)-https?://.+", name)
    return match.group(1) if match else ""


def confluent_logout() -> None:
    """Sign the Confluent CLI out (best effort), so a shared machine keeps no login."""
    try:
        subprocess.run(
            [processes.exe("confluent"), "logout"],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        pass
