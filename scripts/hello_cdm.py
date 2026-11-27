#!/usr/bin/env python3
"""Smoke test: CDMV Python environment for OMOP CDM / PostgreSQL course work."""

import sys


def main() -> None:
    version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    print(f"CDMV OK — Python {version}")
    print("OMOP CDM / PostgreSQL course scaffolding is ready.")


if __name__ == "__main__":
    main()
