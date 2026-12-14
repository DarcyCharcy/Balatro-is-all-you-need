"""Exercise the installable directory without the rest of the checkout."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "balatro"


class DistributionTests(unittest.TestCase):
    def test_internal_references_portable(self):
        for doc in [ROOT / "README.md", ROOT / "README_CN.md", *SKILL.rglob("*.md")]:
            for link in re.findall(r"\]\(([^)\s]+)\)", doc.read_text(encoding="utf-8")):
                if link.startswith("https://"):
                    continue
                target = (doc.parent / urlsplit(link).path).resolve()
                with self.subTest(document=doc.name, target=link):
                    self.assertTrue(target.exists())
                    boundary = SKILL if SKILL in doc.parents else ROOT
                    self.assertTrue(target.is_relative_to(boundary))

    def test_standalone_install(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            install = base / "custom dir" / "skills" / "balatro"
            shutil.copytree(SKILL, install, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            self.assertEqual((ROOT / "LICENSE").read_bytes(), (install / "LICENSE").read_bytes())
            for name, args, expectation in [
                (
                    "score",
                    ["demo", "--optimize", "played,jokers"],
                    lambda result: result["gain"] == 2792,
                ),
                (
                    "hands",
                    ["JS", "JH", "2D", "--top", "1"],
                    lambda result: result[0]["hand"] == "pair",
                ),
                (
                    "runs",
                    ["route", "--available", "white", "red"],
                    lambda result: result["stake"] == "red",
                ),
                (
                    "verify",
                    ["--plan", "A", "--raised", "A", "--expected", "high", "--preview", "high"],
                    lambda result: result["matches"],
                ),
            ]:
                with self.subTest(name=name):
                    result = subprocess.run(
                        [
                            sys.executable,
                            "-B",
                            "-S",
                            str(install / "scripts" / f"{name}.py"),
                            *args,
                        ],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        cwd=base,
                        check=True,
                    )
                    self.assertTrue(expectation(json.loads(result.stdout)))


if __name__ == "__main__":
    unittest.main()
