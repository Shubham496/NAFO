"""CLI entrypoint for ``python -m src.social_export``."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
