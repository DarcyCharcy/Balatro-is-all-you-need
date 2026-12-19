"""Test the R23 and R24 policy changes on temporary copies of the R22 release."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PATH = Path("skills/balatro/scripts/red_gold")
OVERLAYS = {
    "R22": (),
    "R23": ("earnings", "pay_prior", "vessel_guard"),
    "R24": ("refresh_edge", "refresh_prior", "edge_terms"),
}


def compare(cash):
    # Only apply repository-owned edits, in a disposable, standalone directory.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with tempfile.TemporaryDirectory(prefix="balatro-preview-") as tmp:
        folder = Path(tmp)
        env["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
        model = folder / PATH
        shutil.copytree(
            ROOT / PATH,
            model,
            ignore=shutil.ignore_patterns(".build", "__pycache__", ".*_cache", "*.pyc"),
        )
        refs = model.parents[1] / "references"
        refs.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "skills/balatro/references/r22-results.json", refs / "r22-results.json")
        shutil.copyfile(HERE / "probe.py", model / "probe.py")
        python = [sys.executable, "-B", "-S"]
        subprocess.run([*python, "advise.py", "build"], cwd=model, check=True, stdout=subprocess.DEVNULL)
        rows = []
        for label, names in OVERLAYS.items():
            if names:
                for name in names:
                    shutil.copyfile(HERE / f"{name}.py", model / f"{name}.py")
                patch = HERE / f"{label.lower()}.patch"
                subprocess.run(["git", "apply", str(patch)], cwd=folder, env=env, check=True)
            output = subprocess.check_output(
                [*python, "probe.py", label, str(cash)],
                cwd=model,
                text=True,
            )
            rows.append(json.loads(output))
        return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cash", type=int, default=34)
    args = parser.parse_args()
    if not 0 <= args.cash <= 999:
        parser.error("--cash must be in [0, 999]")
    print(json.dumps(compare(args.cash), indent=2))
