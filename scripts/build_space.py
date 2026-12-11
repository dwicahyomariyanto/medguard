"""Assemble the Hugging Face Space folder: the package, the Space Dockerfile and Space README.

    python scripts/build_space.py build/space
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("pyproject.toml", "LICENSE", "NOTICE"):
        shutil.copy(ROOT / name, out / name)
    shutil.copy(ROOT / "infra/hf-space/Dockerfile", out / "Dockerfile")
    shutil.copy(ROOT / "infra/hf-space/README.md", out / "README.md")
    shutil.copytree(ROOT / "src", out / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "build/space"))
    print("space folder ready")
