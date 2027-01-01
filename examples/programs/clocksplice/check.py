"""Run exact comparisons and resume only a verified prefix of the same plan."""
import argparse
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import tempfile
import time

from audit import audit_batch
from build import (BUILD, FLAGS, GRANTS, HERE, V, atomic, identity, receipts,
                   sha, sources, verify_artifact)
from chunks import chunk_batches, chunk_limits, frame_errors
from drift import audit_quality, drift_batches
from held import alter, audit_shifts, held_batches
from negative import negative_batches
from intervals import coverage, interval_batches
from inverse import audit_ranges, inverse_batches
from joins import join_batches
from points import index_limits, original_answers, point_batches
from streams import audit_runs, merge_batches
from windows import audit_windows, window_batches, window_limits
from regression import BATCH, REPEATS, SEEDS, SHIFT, boundaries, check_translation, seeded, translate

TIMEOUT = int(os.environ.get("CLOCKSPLICE_TIMEOUT", "600"))
COMMANDS = {
    "reference": [BUILD / "reference"],
    "native": [BUILD / "native"],
    "interpreter": [V, "run", BUILD / "clock.vvair", *FLAGS, "--engine", "interpreter", *GRANTS],
}


@dataclass(frozen=True)
class Batch:
    name: str
    data: bytes
    count: int
    status: int = 0
    expected: bytes | None = None
    seeds: range | None = None

    def manifest(self):
        return {"name": self.name, "bytes": len(self.data), "sha256": sha(self.data),
                "count": self.count, "status": self.status,
                "golden": None if self.expected is None else sha(self.expected),
                "seeds": [self.seeds.start, self.seeds.stop - 1] if self.seeds else None}


def original():
    field = (HERE / "field.txt").read_bytes()
    golden = (HERE / "field.expected").read_bytes()
    limits, limit_output, count = boundaries()
    groups = [Batch("field", field, 7, 2, golden), Batch("bounds", limits, count, 2, limit_output)]
    for start in range(0, len(SEEDS), BATCH):
        seeds = SEEDS[start:start+BATCH]
        lines = [seeded(seed) for seed in seeds]
        data = "".join(s + "\n" + translate(s) + "\n" for s in lines).encode()
        groups.append(Batch(f"seeds-{seeds.start}-{seeds.stop - 1}", data, 2*len(seeds),
                            expected=original_answers(data), seeds=seeds))
    if sha(b"".join(g.data for g in groups[2:])) != (
            "dc82264656ad47f4cedd6524ff7f687a235aeda467affc750cc77c38c04b293a"):
        raise ValueError("generated input changed")
    return groups


def cases(*generators):
    def build():
        return [Batch(*case) for generator in generators for case in generator()]
    return build


SUITES = {
    "original": original,
    "points": cases(point_batches, index_limits),
    "chunks": cases(chunk_batches, chunk_limits, frame_errors),
    "intervals": cases(interval_batches),
    "inverse": cases(inverse_batches),
    "drift": cases(drift_batches),
    "merge": cases(merge_batches),
    "joins": cases(join_batches),
    "windows": cases(window_batches, window_limits),
    "held": cases(held_batches, negative_batches),
}


def population(suite):
    if suite == "all":
        return [g for build in SUITES.values() for g in build()]
    if suite == "checkpoint":
        # Keep field, boundary and one full seed batch. Replay a fixed
        # control from every earlier feature and all newly added cases.
        result = original()[:3]
        previous = list(SUITES)[1:-1]
        for name in previous:
            index = 2 if name == "chunks" else 0
            result.append(SUITES[name]()[index])
        result.extend(SUITES[next(reversed(SUITES))]())
        return result
    return SUITES[suite]()


def execute(name, data):
    with tempfile.TemporaryDirectory(dir=BUILD) as wd:
        start = time.perf_counter_ns()
        p = subprocess.run(COMMANDS[name], cwd=wd, input=data, capture_output=True, timeout=TIMEOUT)
        ms = (time.perf_counter_ns() - start) / 1e6
        if list(Path(wd).iterdir()):
            raise AssertionError(f"{name} wrote unexpected files")
    return (p.returncode, p.stdout, p.stderr), ms


def compare(label, expected, actual):
    for field, want, got in zip(("status", "stdout", "stderr"), expected, actual, strict=True):
        if want == got:
            continue
        if field == "status":
            raise AssertionError(f"{label} status {got}, expected {want}, stderr {actual[2][:300]!r}")
        i = next((i for i, (x, y) in enumerate(zip(want, got)) if x != y), min(len(want), len(got)))
        raise AssertionError(f"{label} {field} byte {i}, expected {want[i:i+80]!r}, got {got[i:i+80]!r}")


def refuse(error, f, *args):
    try:
        f(*args)
    except error:
        return
    raise AssertionError(f"missed negative control in {f.__name__}")


def witness(batch, oracle):
    status, out, err = oracle
    if status != batch.status or err or not out:
        raise AssertionError(f"{batch.name} reference status={status} stderr={err[:300]!r} output={out[:100]!r}")
    if batch.expected is not None:
        compare(batch.name + " independent check", (batch.status, batch.expected, b""), oracle)
    stats = {}
    if batch.seeds:
        lines = [seeded(s) for s in batch.seeds]
        n, mapped, _ = check_translation(batch.seeds, lines, out)
        stats.update(events=n, mapped=mapped, shift=SHIFT, pairs=len(lines))
    if batch.name.startswith(("points-", "index-limit")):
        stats["point_queries"] = out.count(b"\np ")
        want = 5 if batch.name == "index-limit" else 100 * batch.count
        if stats["point_queries"] != want:
            raise AssertionError(f"missing point queries in {batch.name}")
    if batch.name.startswith(("splits-", "schedules-", "chunk-", "framing")):
        lines = out.splitlines()
        headers = [r.split() for r in lines if r.startswith(b"session ")]
        errors = sum(r.startswith(b"error ") for r in lines)
        if errors + sum(r.startswith(b"ok ") for r in lines) != batch.count:
            raise AssertionError("partial or duplicated session")
        peak = max((int(r[4]) for r in headers), default=0)
        if peak > 256:
            raise AssertionError("partial record exceeded limit")
        stats.update(framed=len(headers), errors=errors, peak_buffer=peak)
    if batch.name.startswith("intervals-"):
        stats.update(coverage(out))
        if stats["intervals"] != 30:
            raise AssertionError("missing interval answers")
        if batch.name == "intervals-41000-0":
            refuse(AssertionError, coverage, out.replace(b"piece 3 9 ", b"piece 4 9 ", 1))
            refuse(AssertionError, coverage, out.replace(b"piece 9 17 ", b"piece 8 17 ", 1))
    if batch.name.startswith(("inverse-5", "inverse-wide")):
        stats.update(audit_ranges(batch.data, out))
    if batch.name.startswith("drift-") and batch.status == 0:
        stats.update(coverage(out))
        if batch.count == 4:
            stats.update(audit_quality(out))
    if batch.name.startswith("merge-7"):
        stats.update(audit_batch(batch.data, out))
        stats.update(audit_runs(batch.data, out))
        if stats["interleaved"] != 4 or stats["widths"] != batch.count:
            raise AssertionError("incomplete run-size coverage")
    if batch.name.startswith(("join-8", "join-dense")):
        stats.update(audit_batch(batch.data, out))
        if stats["sessions"] != batch.count:
            raise AssertionError("missing joins")
        if batch.name == "join-dense":
            assert stats["matches"] == 3 and stats["cutoffs"] == 1
            assert b" 250000 3 0 0 truncated\n" in out
    if batch.name.startswith("windows-"):
        stats.update(audit_windows(batch.data, out))
        if stats["scans"] != batch.count or stats["invalid"] != 4*batch.count:
            raise AssertionError("incomplete window controls")
    if batch.name.startswith("held-"):
        stats.update(audit_batch(batch.data, out))
        stats.update(audit_shifts(out))
        stats.update(coverage(out))
        if stats["held"] * 3 != batch.count or stats["intervals"] != batch.count:
            raise AssertionError("held recording incomplete")
        if batch.name == "held-101000-101003":
            refuse(AssertionError, audit_shifts, alter(out, False))
            refuse(AssertionError, audit_batch, batch.data, alter(out, True))
            stats.update(changed_tick=1, lost_match=1)
    if batch.name.startswith("negative-"):
        stats.update(negative=batch.count, negative_events=sum(
            int(line.split()[2]) for line in out.splitlines() if line.startswith(b"ok ")))
    return stats


def summary(result):
    code, out, err = result
    return {"exit": code, "rows": out.count(b"\n"), "stdout": sha(out), "stderr": sha(err), "files": []}


def change_answer(batch, out):
    if batch.name == "held-101000-101003":
        return alter(out, True)
    if batch.name == "field":
        return out.replace(b"8 -1 0\n", b"8 -2 0\n", 1)
    return out[:-1] + b"!\n"


def verify_batch(batch, cached, ordinal):
    oracle, _ = execute("reference", batch.data)
    stats = witness(batch, oracle)
    entry = {"batch": batch.manifest(), "stats": stats, "routes": dict.fromkeys(COMMANDS, summary(oracle))}
    if cached is not None:
        if entry != cached:
            raise ValueError(f"stored result disagrees with fresh Rust for {batch.name}")
        return entry
    mutant = (oracle[0], change_answer(batch, oracle[1]), oracle[2])
    for name in (["native", "interpreter"] if ordinal % 2 == 0 else ["interpreter", "native"]):
        actual, _ = execute(name, batch.data)
        compare(batch.name + " " + name, oracle, actual)
        refuse(AssertionError, compare, name + " altered answer", mutant, actual)
        entry["routes"][name] = summary(actual)
    return entry


def manifest(groups):
    plan = [batch.manifest() for batch in groups]
    if len({m["name"] for m in plan}) != len(groups) or any(m["count"] < 1 for m in plan):
        raise ValueError("duplicate or empty batch")
    return {"builds": receipts(), "driver": sources(HERE, "*.py"),
            "reference_hash_tool": sha(Path("/usr/bin/sha256sum").read_bytes()),
            "runtime": platform.python_version(), "plan": plan}


def validate(saved, current):
    if saved["manifest"] != current:
        raise ValueError("changed inputs or compiler")
    records = saved["completed"]
    if [row["batch"] for row in records] != current["plan"][:len(records)]:
        raise ValueError("duplicate, missing or reordered batch")
    return records


def controls(current, records):
    duplicate = [records[0], *records]
    refuse(ValueError, validate, {"manifest": current, "completed": duplicate}, current)
    if len(records) > 1:
        refuse(ValueError, validate, {"manifest": current, "completed": records[1:]}, current)
    for key in ("builds", "plan"):
        refuse(ValueError, validate, {"manifest": {**current, key: None}, "completed": records}, current)
    # Substitute a different, executable image for the expected native binary.
    refuse(ValueError, verify_artifact, BUILD / "reference", current["builds"]["native"]["artifact"])
    print("refused duplicate changed-plan changed-build stale-executable", flush=True)


def timings(batch, label=""):
    answer, _ = execute("reference", batch.data)
    times = {name: [] for name in COMMANDS}
    for i in range(REPEATS):
        names = list(COMMANDS)
        start = i % len(names)
        for name in names[start:] + names[:start]:
            actual, ms = execute(name, batch.data)
            compare("timed " + name, answer, actual)
            times[name].append(ms)
    count = sum(int(row.split()[2]) for row in answer[1].splitlines() if row.startswith(b"ok "))
    for name, samples in times.items():
        ms = statistics.median(samples)
        print(f"{label}{name} traces={batch.count} bytes={len(batch.data)} sha256={sha(batch.data)} "
              f"median_ms={ms:.3f} events={count} events_per_s={1000*count/ms:.3f} "
              f"samples_ms={[round(x, 3) for x in samples]}")


def run(args, path, groups):
    expected = sum(g.count for g in groups)
    completed = rows = reused = 0
    try:
        current = manifest(groups)
        print(f"host={platform.node()} ledger={path} identity={identity(current)} expected={expected}", flush=True)
        if args.resume:
            records = validate(json.loads(path.read_bytes()), current)
        elif path.exists():
            raise ValueError("ledger already exists, use --resume or choose a new ledger")
        else:
            records = []
        old = len(records)
        for i, batch in enumerate(groups):
            cached = records[i] if i < old else None
            record = verify_batch(batch, cached, i)
            if cached is None:
                records.append(record)
                atomic(path, {"manifest": current, "completed": records})
            else:
                reused += batch.count
            completed += batch.count
            rows += record["routes"]["reference"]["rows"]
            print(f"{batch.name} completed={completed}/{expected} rows={rows} reused={reused} "
                  f"stats={record['stats']}", flush=True)
            if args.interrupt_after == i + 1:
                print(f"partial expected={expected} completed={completed} rows={rows} reason=interrupted", flush=True)
                os._exit(75)
        controls(current, records)
        if args.time:
            subset = "".join(seeded(s) + "\n" for s in SEEDS[:BATCH]).encode()
            timings(Batch("timing", subset, BATCH))
            for group in groups:
                if group.name.startswith("held-"):
                    timings(group, label="held ")
                    break
        if completed != expected or rows < expected or len(records) != len(groups):
            raise ValueError("incomplete comparison")
        if manifest(groups) != current or validate(json.loads(path.read_bytes()), current) != records:
            raise ValueError("inputs or ledger changed during replay")
    except Exception as exc:
        state = "partial" if isinstance(exc, subprocess.TimeoutExpired) else "failed"
        print(f"{state} expected={expected} completed={completed} rows={rows} reason={exc}", flush=True)
        raise
    print(f"complete expected={expected} completed={completed} rows={rows} reused={reused} "
          f"per_route=reference,native,interpreter mutants={2*len(groups)} proof={identity(records)}")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("fixture assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--suite", choices=["all", "checkpoint", *SUITES], default="all")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--interrupt-after", type=int)
    parser.add_argument("--time", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.ledger):
        parser.error("ledger must be a simple name")
    path = BUILD / (args.ledger + ".ledger.json")
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(args, path, population(args.suite))
