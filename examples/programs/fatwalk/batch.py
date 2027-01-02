"""Frozen identities and raw boot fields for the original 140 inputs."""
import hashlib
import json
from pathlib import Path
import struct
import sys

from images import SEED_COUNT, SEED_FIRST, controls, varied

MANIFEST = Path(__file__).with_name("batch.jsonl")
HEADER = {"format": "fatwalk-batch", "version": 1, "cases": 140, "fatal": 19,
          "bpb": ["sector_bytes", "stride", "reserved", "copies", "root_slots",
                  "total16", "fat_sectors", "total32"]}


def original():
    yield from controls()
    for seed in range(SEED_FIRST, SEED_FIRST + SEED_COUNT):
        yield seed, varied(seed), None


def describe(label, data, expected):
    fatal = expected if expected and "\n" not in expected else None
    bpb = None
    if data is not None and len(data) >= 512:
        bpb = list(struct.unpack_from("<HBHBHHxH8xI", data, 11))
    return {"id": label, "bytes": len(data) if data is not None else None,
            "sha256": hashlib.sha256(data).hexdigest() if data is not None else None,
            "bpb": bpb, "refusal": fatal}


def frozen():
    with MANIFEST.open() as stream:
        if json.loads(next(stream)) != HEADER:
            raise ValueError("wrong batch header")
        for item, line in zip(original(), stream, strict=True):
            if json.loads(line) != describe(*item):
                raise ValueError(f"batch drift for {item[0]}")
            yield item


def write():
    rows = [describe(*case) for case in original()]
    if (len(rows) != HEADER["cases"] or sum(bool(r["refusal"]) for r in rows) != HEADER["fatal"]
            or len(set(row["id"] for row in rows)) != len(rows)):
        raise ValueError("unexpected population")
    with MANIFEST.open("x") as stream:
        for row in [HEADER, *rows]:
            print(json.dumps(row, separators=(",", ":")), file=stream)
    print(f"complete expected=140 completed={len(rows)} results={len(rows)} fatal=19")


if __name__ == "__main__":
    try:
        write()
    except Exception as error:
        print(f"failed expected=140 completed=0 results=0 reason={error}", file=sys.stderr)
        sys.exit(1)
