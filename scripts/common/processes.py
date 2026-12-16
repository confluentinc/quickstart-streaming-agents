"""Cross-platform helpers for starting the CLIs deploy and destroy call (confluent, terraform). Stdlib only."""

from __future__ import annotations

import os
import shutil
import sys
from typing import Dict, Optional

WINDOWS = sys.platform == "win32"


def exe(name: str) -> str:
    """The program to put first in a subprocess argv for a tool found on PATH.

    Windows' CreateProcess finds `name.exe` on PATH but not `name.cmd` or `name.bat`,
    so a shim gets its full path (from shutil.which). Everywhere else the bare name is kept.
    """
    if WINDOWS:
        found = shutil.which(name)
        if found and found.lower().endswith((".cmd", ".bat")):
            return found
    return name


def terraform_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """This process's environment for a Terraform child, with every TF_VAR_ name lower-cased after the prefix.

    Windows' os.environ upper-cases names, so TF_VAR_cloud_region set from Python reaches
    Terraform as TF_VAR_CLOUD_REGION, and Terraform (case-sensitive) silently ignores it.
    Every variable under terraform/ is lower-case.
    """
    environ = dict(os.environ if environ is None else environ)
    if not WINDOWS:
        return environ
    return {
        (
            "TF_VAR_" + key[7:].lower() if key.upper().startswith("TF_VAR_") else key
        ): value
        for key, value in environ.items()
    }
