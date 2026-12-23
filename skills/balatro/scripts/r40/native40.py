"""Explicit local builds for the R25 draw calculator and R40 rollout simulator."""

import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from paths40 import RED, ROOT, digest, use_reference


def library():
    ext = "dylib" if sys.platform == "darwin" else "so"
    tag = digest(ROOT / "roll34.cpp")[:12] + "-" + digest(RED / "drawcalc.cpp")[:12]
    return ROOT / ".build" / f"roll34-{platform.machine()}-{tag}.{ext}"


def reference():
    use_reference()
    import native

    return native


def check():
    if not library().is_file() or not reference().library().is_file():
        raise ValueError(
            "Build the local C++17 helpers first with python3 scripts/r40/shops.py build."
        )


def build():
    if sys.platform not in ("darwin", "linux"):
        raise ValueError("The R40 simulator build supports macOS and Linux.")
    compiler = shutil.which("c++")
    if not compiler:
        raise ValueError("Install a C++17 compiler with c++ on PATH.")
    draw = reference().build()
    dest = library()
    dest.parent.mkdir(parents=True, exist_ok=True)
    link = "-dynamiclib" if sys.platform == "darwin" else "-shared"
    with tempfile.TemporaryDirectory(dir=dest.parent) as temporary:
        stage = Path(temporary) / dest.name
        subprocess.run(
            [
                compiler,
                "-std=c++17",
                "-O3",
                "-fPIC",
                link,
                "-I",
                str(RED),
                str(ROOT / "roll34.cpp"),
                "-o",
                str(stage),
            ],
            check=True,
        )
        stage.replace(dest)
    return [draw.name, dest.name]
