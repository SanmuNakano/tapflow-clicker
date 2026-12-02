from __future__ import annotations

# Use a static import so packagers can discover the full source tree.
from src.tapflow.app import main


if __name__ == "__main__":
    raise SystemExit(main())
