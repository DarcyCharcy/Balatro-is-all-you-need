"""Explicit, local build of the Monte Carlo helper for the optional R22 policy."""

import hashlib
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().with_name("drawcalc.cpp")


def library():
    suffix = "dylib" if sys.platform == "darwin" else "so"
    tag = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:16]
    return SOURCE.parent / ".build" / f"drawcalc-{platform.machine()}-{tag}.{suffix}"


def build():
    if sys.platform not in ("darwin", "linux"):
        raise RuntimeError("The optional R22 build supports macOS and Linux.")
    compiler = shutil.which("c++")
    if compiler is None:
        raise RuntimeError("Install a C++17 compiler (c++ on PATH) before building R22.")
    output = library()
    output.parent.mkdir(exist_ok=True)
    link = "-dynamiclib" if sys.platform == "darwin" else "-shared"
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        pending = Path(tmp) / output.name
        subprocess.run(
            [compiler, "-std=c++17", "-O3", "-fPIC", link, str(SOURCE), "-o", str(pending)],
            check=True,
        )
        pending.replace(output)
    return output
