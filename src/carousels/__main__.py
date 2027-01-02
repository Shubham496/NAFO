"""Allow running standalone carousels via ``python -m src.carousels``."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
