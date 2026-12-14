#!/usr/bin/env python3
"""
Lab 3 data generation: replays the pre-generated ride requests from
assets/lab3/data/ride_requests.jsonl into the ride_requests topic
(via publish_lab3_data). The replay purges ride_requests first, then exits.

Usage:
    uv run lab3_datagen            # Purge and replay ride_requests
    uv run lab3_datagen --dry-run  # Validate setup without publishing
"""

import argparse
import subprocess
import sys

from .common.terraform import get_project_root
from .common.logging_utils import setup_logging


def create_argument_parser() -> argparse.ArgumentParser:
    """Create and configure argument parser."""
    parser = argparse.ArgumentParser(
        prog="lab3_datagen",
        description="Replay Lab 3 ride request data into Confluent Cloud",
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
    logger.info("Lab3 Anomaly Detection - Data Generation")

    try:
        project_root = get_project_root()
        data_file = project_root / "assets" / "lab3" / "data" / "ride_requests.jsonl"
        if not data_file.exists():
            logger.error(f"Data file not found: {data_file}")
            sys.exit(1)

        cmd = ["uv", "run", "publish_lab3_data", "--data-file", str(data_file)]
        if args.verbose:
            cmd.append("--verbose")
        if args.dry_run:
            cmd.append("--dry-run")
        result = subprocess.run(cmd, cwd=project_root)
    except KeyboardInterrupt:
        logger.info("Operation cancelled by user")
        sys.exit(130)
    except Exception as e:
        logger.error(f"Failed to publish Lab 3 data: {e}")
        sys.exit(1)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
