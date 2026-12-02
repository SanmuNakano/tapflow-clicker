from __future__ import annotations

from pathlib import Path

# Allow python -m tapflow inside a source checkout without installing a package.
__path__.append(str(Path(__file__).resolve().parents[1] / "src" / "tapflow"))
