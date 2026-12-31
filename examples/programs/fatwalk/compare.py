"""Differential replay, one immutable volume and one interpreter process per case."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

import batch
import build
from build import BUILD, CARDS, FLAGS, GRANTS, V
from images import GOLD, SEED_COUNT, SEED_FIRST

TIMED = 21
BATCH = 16
ROUTES = {
    "rust": [BUILD / "reference"],
    "native": [BUILD / "native"],
    "interpreter": [V, "run", BUILD / "main.vvair", "--engine", "interpreter", *FLAGS, *GRANTS],
}


def require(value, reason):
    if not value:
        raise AssertionError(reason)


def compare(label, expected, observed):
    for field, want, got in zip(("exit", "stdout", "stderr"), expected, observed, strict=True):
        if want == got:
            continue
        if field != "exit":
            i = next((i for i, (a, b) in enumerate(zip(want, got)) if a != b),
                     min(len(want), len(got)))
            raise AssertionError(f"{label} {field} at {i}, expected {want[i:i+96]!r}, got {got[i:i+96]!r}")
        raise AssertionError(f"{label} exit expected {want}, got {got}")


def invoke(command, payload=None):
    start = time.perf_counter_ns()
    p = subprocess.run(command, cwd=CARDS, input=payload, capture_output=True, timeout=120)
    return (p.returncode, p.stdout, p.stderr), (time.perf_counter_ns() - start) / 1e6


def fingerprint(path):
    s = path.lstat()
    return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


@contextmanager
def install(files):
    require(not CARDS.is_symlink() and not list(CARDS.iterdir()), "need empty input directory")
    created = []
    try:
        for name, data in files.items():
            path = CARDS / name
            with path.open("xb") as output:
                created.append(path)
                output.write(data)
            path.chmod(0o400)
        state = [fingerprint(p) for p in [CARDS, *created]]

        def unchanged():
            require(state == [fingerprint(p) for p in [CARDS, *created]]
                    and set(CARDS.iterdir()) == set(created)
                    and all(p.read_bytes() == files[p.name] for p in created),
                    "input directory or image changed")

        yield unchanged
    finally:
        for path in created:
            path.unlink()


def hand_answer(label, expected, result):
    code, text, errors = result
    if expected is None:
        require(code == 0 and text and not errors, f"{label} invalid reference {result!r}")
    elif expected and "\n" not in expected:
        compare(label, (2, b"", (expected + "\n").encode()), result)
    else:
        compare(label, (0, expected.encode(), b""), result)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Replay:
    def __init__(self, log):
        self.log = log
        self.total = 0
        self.fatal = 0
        self.records = 0
        self.mutations = 0
        self.routes = Counter()
        self.times = {key: [] for key in ROUTES}

    def run(self, label, data, *, bpb=None, timed=False):
        order = list(ROUTES)
        k = self.total % len(order)
        results = {}
        meta = {"id": label, "sha256": sha(data) if data is not None else None, "routes": {}}
        with install({"card.img": data} if data is not None else {}) as unchanged:
            for engine in order[k:] + order[:k]:
                result, ms = invoke(ROUTES[engine])
                unchanged()
                results[engine] = result
                if timed:
                    self.times[engine].append(ms)
                self.routes[engine] += 1
                meta["routes"][engine] = dict(ms=ms, exit=result[0], stdout=sha(result[1]),
                                              stderr=sha(result[2]))
            if bpb is not None:
                fields, _ = invoke([*ROUTES["rust"], "--geometry"])
                unchanged()
                compare(label, (0, (" ".join(map(str, bpb)) + "\n").encode(), b""), fields)
            for route in ("native", "interpreter"):
                compare(f"{label} {route}", results["rust"], results[route])
        print(json.dumps(meta), file=self.log, flush=True)
        self.total += 1
        if self.total % BATCH == 0:
            print(f"matched={self.total} last={label}", flush=True)
        return results["native"]

    def original(self):
        unique = set()
        for label, data, expected in batch.frozen():
            if isinstance(label, int):
                unique.add(sha(data))
            result = self.run(label, data, bpb=batch.describe(label, data, expected)["bpb"],
                              timed=isinstance(label, int) and label < SEED_FIRST + TIMED)
            hand_answer(label, expected, result)
            self.records += result[1].count(b"\n")
            self.fatal += int(result[0] == 2)
            if label == "golden":
                wrong = GOLD.replace("shared=4", "shared=3", 1).encode()
                try:
                    compare("mutant", (0, wrong, b""), result)
                except AssertionError as error:
                    require(str(error).startswith("mutant stdout at"), "wrong mutation rejection")
                    print("detected changed owner in golden record 1 (4 -> 3)")
                    self.mutations += 1
                else:
                    raise AssertionError("accepted changed owner")
        require((self.total, len(unique), self.records, self.fatal, self.mutations)
                == (140, SEED_COUNT, 2077, 19, 1), "original corpus changed")
        for engine, times in self.times.items():
            require(len(times) == TIMED, "timed subset")
            print(f"{engine} median_ms={statistics.median(times):.3f} n={TIMED}", flush=True)


def main():
    wanted = 140
    with (BUILD / "transcript.jsonl").open("w") as log:
        replay = Replay(log)
        try:
            require(__debug__, "run Python without -O")
            build.verify()
            print(f"host={platform.node()} seeds={SEED_FIRST}..{SEED_FIRST+SEED_COUNT-1}",
                  flush=True)
            replay.original()
            require(replay.total == wanted and all(replay.routes[k] == wanted for k in ROUTES),
                    "incomplete comparison")
        except Exception as error:
            print(f"failed expected={wanted} completed={replay.total} results={replay.records} "
                  f"reason={error}", file=sys.stderr)
            return 1
    print(f"complete expected={wanted} completed={replay.total} results={2*replay.total} "
          f"records={replay.records} fatal={replay.fatal} mutations={replay.mutations} "
          f"routes={dict(replay.routes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
