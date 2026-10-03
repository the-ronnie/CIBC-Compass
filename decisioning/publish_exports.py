"""Share the Layer 3-4 export through GitHub without putting data on `main`.

Commits data/exports/layer4/*.parquet to a separate branch, `data-exports`
(exports/layer4/ there), using git plumbing with a temporary index — the
working tree, the current branch and `main` are never touched. Each publish
is a new commit on top of the branch (no force push), so history shows every
re-export. `main` stays code-only, as the hackathon rules and .gitignore want.

    python -m decisioning.export_gold          # refresh the files
    python -m decisioning.publish_exports      # push them to origin/data-exports

On a teammate's laptop (no rebuild needed):

    git fetch origin data-exports
    git restore --source origin/data-exports --worktree -- exports/layer4
    python -m decisioning.import_exports exports/layer4
    rm -r exports            # optional: the files are now in data/compass.duckdb
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from datetime import datetime

from features.db import REPO_ROOT

SRC = REPO_ROOT / "data" / "exports" / "layer4"
BRANCH = "data-exports"
DEST = "exports/layer4"

README = """# Layer 3-4 data export (data, not code)

Built by Aman (Layers 3-4) on curated data with golden IDs. **Deepraj, Divyansh and Rohan: load this into your
own `data/compass.duckdb`** — full instructions (who needs what, when to re-import, troubleshooting) are on `main`
in `docs/notes_for_team.md`, section "For everyone — load Aman's Layer 3-4 tables". Short version, from the root
of your CIBC-Compass folder on `main`:

    git pull --rebase origin main
    git fetch origin data-exports
    git restore --source origin/data-exports --worktree -- exports/layer4
    python3 -m decisioning.import_exports exports/layer4     # Windows: python -m ...

14 tables: gold.nba_recommendations, gold.compass_model_scores, features.hardship_radar,
features.hardship_radar_customer, features.case_context, features.feature_catalogue_trust, features.drift_psi,
features.uplift_by_segment, features.best_call_slot, features.ptp_break_scores, ops.monitoring, ops.evaluation,
ops.fairness_results, ops.model_runs. Synthetic data only. This branch is never merged into main.

Exported {stamp}.
"""


def git(*args: str, env: dict | None = None, input_: bytes | None = None) -> str:
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, env=env, input=input_, capture_output=True, check=True)
    return out.stdout.decode().strip()


def main() -> None:
    files = sorted(SRC.glob("*.parquet"))
    if not files:
        raise SystemExit(f"nothing in {SRC} — run `python -m decisioning.export_gold` first")
    stamp = datetime.now().strftime("%a %d %b %Y %H:%M IST")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
        for f in files:
            blob = git("hash-object", "-w", str(f))
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{DEST}/{f.name}", env=env)
        readme = git("hash-object", "-w", "--stdin", input_=README.format(stamp=stamp).encode())
        git("update-index", "--add", "--cacheinfo", f"100644,{readme},README.md", env=env)
        tree = git("write-tree", env=env)
    git("fetch", "origin", BRANCH) if BRANCH in git("ls-remote", "--heads", "origin", BRANCH) else None
    parent = git("rev-parse", "--verify", "-q", f"origin/{BRANCH}") if BRANCH in git(
        "ls-remote", "--heads", "origin", BRANCH) else ""
    args = ["commit-tree", tree, "-m", f"[L4] Layer 3-4 data export, {stamp}"]
    if parent:
        args[2:2] = ["-p", parent]
    commit = git(*args)
    git("push", "origin", f"{commit}:refs/heads/{BRANCH}")
    size = sum(f.stat().st_size for f in files) / 1e6
    print(f"pushed {len(files)} files ({size:.1f} MB) to origin/{BRANCH} as {commit[:7]}")


if __name__ == "__main__":
    main()
