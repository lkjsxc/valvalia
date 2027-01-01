"""Compare complete C puff calls and stdin invocations on both engines."""
from collections import Counter
from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import zlib

from corpus import FILES, HERE, REVISION, SEED, corpus, digest, require, upstream
from oracle import expected

GRANTS = [arg for name in ("args", "input", "out", "errors", "status")
          for arg in ("--grant", name)]


@dataclass
class Checks:
    label: str
    expected: int
    done: int = 0

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        count = f"{self.done}/{self.expected} {self.label}"
        if error is not None:
            print(f"failed {count}, {error}", file=sys.stderr)
        else:
            require(self.done == self.expected > 0, f"failed {count}, incomplete run")
            print(f"complete {count}", flush=True)


def artifacts(build):
    paths = [build / name for name in ("original", "puff.so", "main.vvair", "native")]
    paths += sorted(HERE.glob("*.vva"))
    paths += [HERE / name for name in ("check.py", "corpus.py", "oracle.py")]
    hashes = {path.name: digest(path.read_bytes()) for path in paths}
    hashes["compiler"] = digest(Path(os.environ["VALVALIA_COMPILER"]).read_bytes())
    return hashes


def interpreter(program, grants=()):
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    library = Path(os.environ.get("VALVALIA_LIBRARY_DIR", compiler.parent / "library")).resolve()
    return [compiler, "run", program, "--engine", "interpreter", "--no-store",
            "--library-dir", library, *grants, "--"]


def commands(build):
    return {"C": [build / "original"], "native": [build / "native"],
            "interpreter": interpreter(build / "main.vvair", GRANTS)}


def run(command, data):
    timeout = int(os.environ.get("VALVALIA_PUFF_TIMEOUT_SECONDS", "600"))
    require(timeout > 0, "expected a positive run timeout")
    with TemporaryDirectory() as directory:
        start = perf_counter_ns()
        result = subprocess.run(command, input=data, capture_output=True,
                                timeout=timeout, cwd=directory)
        elapsed = perf_counter_ns() - start
        require(not os.listdir(directory), f"{command[0]} created files")
    return (result.returncode, result.stdout, result.stderr), elapsed


def compare(label, actual, wanted):
    if actual != wanted:
        code, out, err = actual
        offset = next((i for i, (a, b) in enumerate(zip(out, wanted[1])) if a != b),
                      min(len(out), len(wanted[1])))
        raise ValueError(f"{label}: exit {code} vs {wanted[0]}, stderr {err[:160]!r} vs "
                         f"{wanted[2][:160]!r}, stdout {len(out)} vs {len(wanted[1])} bytes, "
                         f"matching prefix {offset}")


def invocations(cases):
    for case in cases:
        if case.member is not None:
            # Give the C program its original gzip header skip. The raw stream
            # must end with eight unused bytes, the size of the gzip trailer.
            yield case.name, ["-10", "-w"], case.member
        else:
            yield case.name, ["-w"], case.raw
    example = next(case.raw for case in cases if case.name == "wrong-distance")
    yield "scan", [], example
    yield "bad scan", [], b"\x07"
    yield "empty stdin", [], b""
    yield "skip to end", [f"-{len(example)}"], example
    yield "skip past end", ["-999"], example
    yield "repeat skip", ["-1", "-w", "-002"], b"XX" + example + b"abc"
    yield "bad option", ["-q"], example
    yield "fault after stored block", ["-w"], b"\x00\x01\x00\xfe\xffX\x07"


def batch_controls():
    failure = (3, b"", b"invalid puff batch\n")
    yield "empty", b"", failure
    yield "short header", b"\x00" * 7, failure
    yield "short payload", b"\x01" + b"\x00" * 7, failure
    yield "empty raw input", b"\x00" * 8, (0, b"2 0 0 0\n", b"")
    yield "partial next header", b"\x00" * 9, (3, b"2 0 0 0\n", failure[2])


def batches(calls):
    # Only split between calls. Keep a large expansion in its own process.
    batch = []
    for call in calls:
        if batch and (len(batch) == 24 or len(call.reply.prefix) > 262144):
            yield batch
            batch = []
        batch.append(call)
        if len(call.reply.prefix) > 262144:
            yield batch
            batch = []
    if batch:
        yield batch


def check(inputs, build, checks):
    commands_by_name = commands(build)
    reference = commands_by_name.pop("C")
    cases = corpus(upstream(inputs))
    hashes = artifacts(build)
    calls = expected(cases, build / "puff.so")
    requests = list(invocations(cases))
    controls = list(batch_controls())
    require(len(requests) == len(cases) + 8 and len(controls) == 5, "missing controls")
    statuses = dict(sorted(Counter(call.reply.code for call in calls).items()))
    checks.label = "engine checks"
    checks.expected = 2 * (len(calls) + len(requests) + len(controls))
    manifest = dict(seed=SEED, zlib=zlib.ZLIB_RUNTIME_VERSION, artifacts=hashes,
                    upstream=REVISION, pins=FILES, python=platform.python_version(),
                    host=platform.node(), statuses=statuses,
                    calls=[call.record() for call in calls], cli=[], engines={})
    print(f"C and zlib agree on {len(cases)} streams, {len(calls)} C calls, {statuses}",
          flush=True)

    scans = {call.name: call.reply for call in calls if call.limit is None}
    outputs = {call.name: call.reply.prefix for call in calls
               if call.limit is not None and call.reply.code == 0}
    answers = []
    for name, args, data in requests:
        result, _ = run(reference + args, data)
        code, out, err = result
        require(code >= 0, f"{name}: C process died")
        if name in scans:
            require(code == scans[name].code % 256 and out == outputs.get(name, b""),
                    f"{name}: C driver disagrees with puff")
        answers.append(result)
        manifest["cli"].append(dict(name=name, args=args, input=digest(data),
                                    status=code, output=digest(out), stderr=digest(err)))
    for engine, cmd in commands_by_name.items():
        for group in batches(calls):
            data = b"".join(call.encode() for call in group)
            want = b"".join(call.reply.encode() for call in group)
            result, _ = run(cmd + ["--batch"], data)
            compare(f"{engine} batch from {group[0].name} to {group[-1].name}",
                    result, (0, want, b""))
            checks.done += len(group)
        print(f"{engine} matched {len(calls)} direct calls", flush=True)
        for name, data, want in controls:
            result, _ = run(cmd + ["--batch"], data)
            compare(f"{engine} {name}", result, want)
            checks.done += 1
        for (name, args, data), want in zip(requests, answers, strict=True):
            result, _ = run(cmd + args, data)
            compare(f"{engine} {name}", result, want)
            checks.done += 1
        manifest["engines"][engine] = dict(calls=len(calls), cli=len(requests),
                                           framing=len(controls))
        print(f"{engine} matched {len(requests)} C invocations and {len(controls)} "
              "framing controls", flush=True)
    require(checks.done == checks.expected, "incomplete engine comparison")
    require(artifacts(build) == hashes, "inputs changed during comparison")
    manifest["completed"] = checks.done
    manifest["expected"] = checks.expected
    receipt = json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    (build / "comparison.json").write_text(receipt)
    print(f"comparison SHA-256 {digest(receipt.encode())}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 check.py EXTERNAL_DIRECTORY BUILD")
    build_dir = Path(sys.argv[2]).resolve()
    (build_dir / "comparison.json").unlink(missing_ok=True)
    with Checks("input streams", 183) as checks:
        check(Path(sys.argv[1]), build_dir, checks)
