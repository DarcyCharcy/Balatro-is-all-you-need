"""Stream one sanitized decision at a time from the public benchmark."""

import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def shops():
    # The gzip member is a JSON array, with one shop per line for low-memory readers.
    with gzip.open(RESULTS / "r40.json.gz", "rb") as f:
        for line in f:
            data = line.strip().removeprefix(b"[").removesuffix(b"]").removesuffix(b",")
            if data:
                yield json.loads(data)
