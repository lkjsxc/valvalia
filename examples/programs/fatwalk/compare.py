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
import copies
import edits
import longnames
import mixed
import orphans
import owners
import payloads
import regions
import selections
from build import BUILD, CARDS, FLAGS, GRANTS, V
from images import GOLD, SEED_COUNT, SEED_FIRST

STAGES = {
    2: (regions, 2),
    3: (copies, 66),
    4: (longnames, 2),
    5: (owners, 2),
    6: (orphans, 1),
    7: (payloads, 2),
    8: (edits, 183),
    9: (selections, 13),
    10: (mixed, 130),
}
AUDITS = [
    regions.audit,
    copies.audit,
    longnames.audit,
    owners.check_owners,
    orphans.partition,
    payloads.audit,
]
CONTROL = {"golden", "owner-groups", "directory-cycle", "missing", "last-short", "damage"}
# SHA-256 of concatenated binary stdout digests from the original three-way replay.
LEGACY = {False: "b3670156069cf8c365f9052e00fa0c304ef136011903ef987a088c4613d98b47",
          True: "b6474401ae1066131b33714ec25d11ff743f5d3a7f3798cd493a4a49946c72d5"}
TIMED = 21
BATCH = 16
TIMEOUT = int(os.environ.get("VALVALIA_FATWALK_TIMEOUT", "240"))
if TIMEOUT <= 0:
    raise ValueError("VALVALIA_FATWALK_TIMEOUT must be positive")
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
    p = subprocess.run(command, cwd=CARDS, input=payload, capture_output=True, timeout=TIMEOUT)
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
        self.files = self.payload = self.witnesses = 0
        self.times = {key: [] for key in ROUTES}

    def verify_plans(self, text, unchanged, shift):
        plans = [row for row in text.splitlines(keepends=True) if row.startswith(b"plan\t")]
        size = sum(int(row.split(b"\t")[3]) for row in plans)
        result, _ = invoke([*ROUTES["rust"], "--verify"], b"".join(plans))
        unchanged()
        compare("reconstructed payloads", (0, f"verified\t{len(plans)}\t{size}\n".encode(), b""), result)
        self.witnesses += 1
        self.files += len(plans)
        self.payload += size
        if shift:
            i = next(i for i, row in enumerate(plans) if b"+" in row)
            fields = plans[i].split(b"\t")
            first, rest = fields[4].split(b"+", 1)
            fields[4] = str(int(first)+512).encode() + b"+" + rest
            plans[i] = b"\t".join(fields)
            wrong, _ = invoke([*ROUTES["rust"], "--verify"], b"".join(plans))
            unchanged()
            compare("one-sector shift", (2, b"", b"plan\n"), wrong)
            self.mutations += 1
            print(f"rejected one-sector shift from {int(first)} to {int(first)+512}")
        return {"files": len(plans), "bytes": size, "shift": shift}

    def run(self, label, data, *, bpb=None, timed=False, shift=False, mode=None, extra=None,
            measure=False):
        order = list(ROUTES)
        k = self.total % len(order)
        results = {}
        meta = {"id": label, "sha256": sha(data) if data is not None else None, "routes": {}}
        files = {"card.img": data} if data is not None else {}
        if mode:
            name = {"compare": "after.img", "query": "query.bin"}[mode]
            files[name] = extra
            meta.update(mode=mode, extra=sha(extra))
        with install(files) as unchanged:
            for engine in order[k:] + order[:k]:
                command = ROUTES[engine]
                if mode:
                    command = [*command, "--", mode] if engine == "interpreter" else [*command, mode]
                if measure:
                    stats = BUILD / f"{label}-{engine}.rss"
                    command = ["/usr/bin/time", "-f", "%M", "-o", stats, *command]
                result, ms = invoke(command)
                unchanged()
                results[engine] = result
                if timed:
                    self.times[engine].append(ms)
                self.routes[engine] += 1
                meta["routes"][engine] = dict(ms=ms, exit=result[0], stdout=sha(result[1]),
                                              stderr=sha(result[2]), lines=result[1].count(b"\n"))
                if measure:
                    rss = int(stats.read_text())
                    meta["routes"][engine]["rss_kib"] = rss
                    print(f"memory host={platform.node()} case={label} route={engine} rss_kib={rss}")
            if bpb is not None:
                fields, _ = invoke([*ROUTES["rust"], "--geometry"])
                unchanged()
                compare(label, (0, (" ".join(map(str, bpb)) + "\n").encode(), b""), fields)
            for route in ("native", "interpreter"):
                compare(f"{label} {route}", results["rust"], results[route])
            if not mode and results["native"][0] == 0:
                meta["payload"] = self.verify_plans(results["native"][1], unchanged, shift)
                for audit in AUDITS:
                    audit(data, results["native"][1])
        print(json.dumps(meta), file=self.log, flush=True)
        self.total += 1
        if self.total % BATCH == 0:
            print(f"matched={self.total} last={label}", flush=True)
        return results["native"]

    def inventory(self, label, data, *, shift=False, measure=False):
        code, text, err = self.run(label, data, shift=shift, measure=measure)
        require(code == 0 and text and not err, f"{label} inventory error {err!r}")
        return text

    def operation(self, label, data, mode, extra, refusal=None):
        code, text, err = self.run(label, data, mode=mode, extra=extra)
        if refusal is not None:
            compare(label, (2, b"", (refusal + "\n").encode()), (code, text, err))
        else:
            require(code == 0 and not err, f"{label} operation error {err!r}")
        return text

    def reject(self, reason, witness, *args):
        try:
            witness(*args)
        except AssertionError as error:
            require(reason in str(error), f"wrong rejection {error}")
            self.mutations += 1
            return
        raise AssertionError(f"missed mutation {reason}")

    def original(self, focused):
        timed = 3 if focused else TIMED
        legacy = hashlib.sha256()
        unique = set()
        for label, data, expected in batch.frozen():
            if focused and label not in CONTROL and label not in range(SEED_FIRST, SEED_FIRST+timed):
                continue
            if isinstance(label, int):
                unique.add(sha(data))
            result = self.run(label, data, bpb=batch.describe(label, data, expected)["bpb"],
                              timed=isinstance(label, int) and label < SEED_FIRST + timed)
            # The complete report has already matched on all routes. Keep the
            # original six-field rows as a separate regression assertion.
            rows = b"".join(row for row in result[1].splitlines(keepends=True)
                            if row[:1].isdigit())
            legacy.update(hashlib.sha256(rows).digest())
            result = result[0], rows, result[2]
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
        require(legacy.hexdigest() == LEGACY[focused], "original ordered records changed")
        require((self.total, len(unique), self.records, self.fatal, self.mutations)
                == ((9, 3, 76, 2, 1) if focused else (140, SEED_COUNT, 2077, 19, 1)), "original corpus changed")
        for engine, times in self.times.items():
            require(len(times) == timed, "timed subset")
            print(f"{engine} median_ms={statistics.median(times):.3f} n={timed}", flush=True)


def main():
    focus = int(sys.argv[1]) if len(sys.argv) == 2 else 0
    if len(sys.argv) > 2 or (focus and focus not in STAGES):
        raise ValueError("unknown checkpoint")
    stages = [STAGES[focus]] if focus else list(STAGES.values())
    wanted = (9 if focus else 140) + sum(n for _, n in stages)
    with (BUILD / "transcript.jsonl").open("w") as log:
        replay = Replay(log)
        try:
            require(__debug__, "run Python without -O")
            build.verify()
            print(f"host={platform.node()} seeds={SEED_FIRST}..{SEED_FIRST+(3 if focus else SEED_COUNT)-1}",
                  flush=True)
            replay.original(bool(focus))
            for module, population in stages:
                begin = replay.total
                module.exercise(replay)
                require(replay.total == begin + population, f"{module.__name__} population")
            require(replay.mutations == 1 + len(stages), "incomplete mutation probes")
            require(replay.total == wanted and all(replay.routes[k] == wanted for k in ROUTES),
                    "incomplete comparison")
        except Exception as error:
            print(f"failed expected={wanted} completed={replay.total} results={replay.records} "
                  f"reason={error}", file=sys.stderr)
            return 1
    print(f"complete expected={wanted} completed={replay.total} results={2*replay.total} "
          f"records={replay.records} fatal={replay.fatal} mutations={replay.mutations} "
          f"verified={replay.witnesses} files={replay.files} bytes={replay.payload} "
          f"routes={dict(replay.routes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
