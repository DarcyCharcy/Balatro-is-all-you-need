"""Local files used by the offline R40 shop policy. No game or profile paths."""

import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "checkpoint"
REFERENCE = ROOT.parent / "r32/checkpoint/r25.json"
RED = ROOT.parent / "red_gold"


def use_reference():
    if str(RED) not in sys.path:
        sys.path.insert(0, str(RED))


def load(path):
    b = path.read_bytes()
    return json.loads(gzip.decompress(b) if path.suffix == ".gz" else b)


def canonical(x):
    return json.dumps(
        x, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    return sha(path.read_bytes())


def store(path, value):
    """Write new fit artifacts only. Existing checkpoints are never overwritten."""
    data = (
        value
        if isinstance(value, bytes)
        else json.dumps(value, ensure_ascii=False, indent=1, allow_nan=False).encode()
    )
    with path.open("xb") as handle:
        handle.write(data)


def reference_weights():
    weights = load(REFERENCE)
    if weights["_study"] or weights["_policy_noise"] or not weights["_midgame"]:
        raise ValueError("Use the original frozen R25 checkpoint.")
    return weights
