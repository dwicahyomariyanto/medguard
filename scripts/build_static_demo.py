"""Build the demo as a static site: every case x model result is computed now by the
current code (the same replay + verification the live API runs) and saved as JSON.

    python scripts/build_static_demo.py build/space <commit>
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

from medguard import demo

ROOT = Path(__file__).resolve().parents[1]


def slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", model)


def build(out: Path, commit: str) -> int:
    if out.exists():
        shutil.rmtree(out)
    (out / "data/runs").mkdir(parents=True)
    cases = demo.list_cases()
    (out / "data/cases.json").write_text(json.dumps(cases))
    n = 0
    for c in cases:
        for m in c["models"]:
            (out / "data/runs" / f"{c['case_id']}__{slug(m)}.json").write_text(json.dumps(demo.run_case(c["case_id"], m)))
            n += 1
    html = (ROOT / "src/medguard/api/demo.html").read_text(encoding="utf-8")
    flag = f"<script>window.MEDGUARD_STATIC = {json.dumps({'commit': commit[:7]})};</script>\n"
    html = html.replace("<script>\n", flag + "<script>\n", 1)
    (out / "index.html").write_text(html, encoding="utf-8")
    shutil.copy(ROOT / "infra/hf-space/README.md", out / "README.md")
    return n


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "build/space")
    print(f"{build(target, sys.argv[2] if len(sys.argv) > 2 else 'local')} results written to {target}")
