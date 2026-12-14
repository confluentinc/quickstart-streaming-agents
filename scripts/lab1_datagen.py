#!/usr/bin/env python3
"""
Lab 1 data generation: publishes the pre-captured customers, products, and
orders from assets/lab1/data/ to Confluent Cloud (via publish_lab1_data).

Usage:
    uv run lab1_datagen                # Publish, pacing orders over time
    uv run lab1_datagen --interval 0   # Publish all orders back-to-back
    uv run lab1_datagen --dry-run      # Validate setup without publishing
"""

import argparse
import subprocess
import sys

from .common.terraform import get_project_root
from .common.logging_utils import setup_logging


def create_argument_parser() -> argparse.ArgumentParser:
    """Create and configure argument parser."""
    parser = argparse.ArgumentParser(
        prog="lab1_datagen",
        description="Publish Lab 1 data (customers, products, orders) to Confluent Cloud",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Seconds between orders. 0 disables pacing. Forwarded to publish_lab1_data.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate setup without publishing",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show detailed output and debug information",
    )
    return parser


def main() -> None:
    """Main entry point."""
    args = create_argument_parser().parse_args()
    logger = setup_logging(args.verbose)
    logger.info("Quickstart Streaming Agents - Lab 1 Data Generation")

    cmd = ["uv", "run", "publish_lab1_data"]
    if args.verbose:
        cmd.append("--verbose")
    if args.dry_run:
        cmd.append("--dry-run")
    if args.interval is not None:
        cmd.extend(["--interval", str(args.interval)])

    try:
        result = subprocess.run(cmd, cwd=get_project_root())
    except KeyboardInterrupt:
        logger.info("Operation cancelled by user")
        sys.exit(130)
    except Exception as e:
        logger.error(f"Failed to publish Lab 1 data: {e}")
        sys.exit(1)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
