"""Batch workloads through independent implementations, one engine at a time."""
import argparse
import difflib
import itertools
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import benchmark
import oracle
import ownership
import thread_checks

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(command, data=b"", timeout=480):
    p = subprocess.run(command, input=data, stdout=subprocess.PIPE, timeout=timeout)
    p.check_returncode()
    return p.stdout


def cases(stage):
    rows = (HERE / "fixtures/bounds.txt").read_text().splitlines()
    results = (HERE / "fixtures/bounds.out").read_text().splitlines()
    yield from zip(rows, [r + "\n" for r in results], strict=True)
    base = "inspect 1 1 0 0 0 0 0"
    yield base + " " * 4096, "error line 0\n"
    yield base + " 0 start 0 " + "z"*25 + " 1", "error name 12\n"
    many = base + "".join(f" 0 start 0 job{i} 1" for i in range(64))
    yield many, "valid 1 1 64 64\n"
    yield many + " 0 start 0 extra 2", "error events 329\n"
    if stage >= 2:
        yield from oracle.workloads(HERE / "fixtures/fifo.txt")
    if stage >= 3:
        yield from oracle.workloads(HERE / "fixtures/pointer.txt")
        yield from oracle.workloads(HERE / "fixtures/sharing.txt")
        for link, a, b in itertools.product(range(3), repeat=3):
            for x, y in itertools.product(range(4), repeat=2):
                row = f"send 3 2 2 {link} 0 2 {a} 1 2 {b}"
                if x:
                    row += f" 0 start 0 A {x}"
                if y:
                    row += f" 0 start 1 B {y}"
                yield row, oracle.answer(row)
    if stage >= 4:
        yield from oracle.workloads(HERE / "fixtures/changes.txt")
        prefix = "send 3 1 1 1 0 1 1 "
        for text, expected in [
            ("0 cancel X", "unknown 11"),
            ("0 start 0 A 1 1 cancel A 2 start 0 B 1", "closed 16"),
            ("0 start 0 A 2 0 cancel A 1 cancel A", "closed 19"),
            ("0 start 0 A 2 0 cancel A 1 start 0 A 1", "duplicate 20"),
            ("0 client 1 0 0", "range 11"),
            ("0 link 2 1000001", "range 12"),
        ]:
            yield prefix + text, f"error {expected}\n"
    if stage >= 5:
        yield from oracle.workloads(HERE / "fixtures/ledger.txt")
        for fixture in ("changes", "pointer", "sharing", "fifo"):
            for row, _ in oracle.workloads(HERE / f"fixtures/{fixture}.txt"):
                ledger = row.replace("send", "ledger", 1)
                yield ledger, oracle.answer(ledger)
    if stage >= 7:
        yield from oracle.workloads(HERE / "fixtures/offers.txt")
        for row, expected in cases(5):
            if row.startswith("ledger ") or (row.startswith("send ") and expected.startswith("error")):
                yield "offer " + row.split(" ", 1)[1], expected
    if stage >= 8:
        yield from oracle.workloads(HERE / "fixtures/retry.txt")
    if stage >= 9:
        yield from oracle.workloads(HERE / "fixtures/fast.txt")
        for fixture in ("ledger", "changes", "retry", "sharing", "offers"):
            for row, _ in oracle.workloads(HERE / f"fixtures/{fixture}.txt"):
                fast = "fast " + row.split(" ", 1)[1]
                yield fast, oracle.answer(fast)
    if stage >= 10:
        for row, expected in oracle.workloads(HERE / "fixtures/ledger.txt"):
            for mode in ("loan", "copy"):
                yield row.replace("ledger", mode, 1), expected


def expand(text):
    """Decode the published cycle format without looking at the workload."""
    result = []
    skipped = 0
    for line in text.splitlines():
        op, tick, repeats, width, *fields = line.split()
        count, n = int(repeats), int(width)
        assert op == "cycle" and 0 < n <= 16 and count > 0 and len(fields) == 2*n
        skipped += count - 1
        for j in range(count):
            for name, start in zip(fields[::2], fields[1::2]):
                result.append((int(tick), name, int(start) + j))
    return result, skipped


def bytes_sent(text):
    result = []
    for line in text.splitlines():
        if line.startswith("send "):
            _, tick, name, offset, length = line.split()
            result.extend((int(tick), name, int(offset) + i) for i in range(int(length)))
    return result


def compact(engine, samples):
    data = "".join(row.replace("fast ", "compact ", 1) + "\n" for row, _ in samples)
    encoded = run(command(engine, HERE / "main.vva"), data.encode()).decode().split(".\n")
    assert encoded.pop() == ""
    skipped = 0
    for text, (row, expected) in zip(encoded, samples, strict=True):
        values, saved = expand(text)
        assert values == bytes_sent(expected), row
        skipped += saved
    assert skipped > 0
    print(engine, len(samples), "compact traces expanded,", skipped, "circuits skipped")


def command(engine, source):
    return [V, "run", source, *FLAGS, "--engine", engine, "--grant", "input", "--grant", "out",
            "--grant", "threads=1"]


def compare(tool, actual, samples):
    replies = actual.decode().split(".\n")
    if len(replies) != len(samples) + 1 or replies[-1]:
        raise AssertionError(f"{tool} framing {len(replies)-1} vs {len(samples)}")
    for i, (line, expected) in enumerate(samples):
        if replies[i] != expected:
            diff = difflib.unified_diff(expected.splitlines(), replies[i].splitlines(),
                                        "expected", tool, lineterm="")
            raise AssertionError(f"case {i} {line[:150]}\n" + "\n".join(diff)[:1600])


def mutation(engine, work):
    source = work / "reset"
    source.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, source)
    file = source / "serial.vva"
    marker = "owner.link.refill();"
    text = file.read_text()
    assert text.count(marker) == 1
    file.write_text(text.replace(marker, "owner.next = 0; " + marker))
    samples = list(oracle.workloads(HERE / "fixtures/pointer.txt"))
    data = "".join(row + "\n" for row, _ in samples).encode()
    changed = run(command(engine, source / "main.vva"), data)
    try:
        compare("pointer reset", changed, samples)
    except AssertionError as error:
        assert str(error).startswith("case 0 ")
    else:
        raise AssertionError("pointer reset escaped")
    wrong = "send 0 A 0 1\nsend 1 A 1 1\nsend 2 B 0 1\nsend 3 B 1 1\n"
    assert changed == (wrong + ".\n" + samples[1][1] + ".\n").encode()
    assert [r.split()[2] for r in samples[0][1].splitlines()] == list("ABAB")
    print(f"{engine} pointer oracle ABAB, scratch AABB rejected, single-client AA agrees")


def probe(engine, name, refusal="", grants=()):
    source = HERE / "probes" / f"{name}.vva"
    cmd = [V, "run", source, *FLAGS, "--engine", engine, *grants]
    proc = subprocess.run(cmd, capture_output=True, timeout=45)
    diag = proc.stderr.decode()
    if refusal:
        assert proc.returncode == 1 and not proc.stdout and refusal in diag, (name, diag)
    else:
        assert proc.returncode == 0 and not proc.stdout and not diag, (name, diag)
    print(engine, name, refusal or "passed")


def limits(engine):
    probe(engine, "clamp")
    probe(engine, "excess", "excess.vva:5: R0009")
    probe(engine, "nested", "nested.vva:7:5: E_CONTRACT sealed invariant requires a live guard")
    probe(engine, "owner_first")
    probe(engine, "nested_excess", "nested_excess.vva:7: R0009")


def verify(engine, stage, work):
    samples = list(cases(stage))
    data = "".join(s + "\n" for s, _ in samples).encode()
    model = work / "rust"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", model])
    compare("rust", run([model], data), samples)
    compare(engine, run(command(engine, HERE / "main.vva"), data), samples)
    if stage >= 3:
        mutation(engine, work)
    if stage >= 6:
        limits(engine)
    if stage >= 9:
        compact(engine, [s for s in samples if s[0].startswith("fast ")])
    if stage >= 10:
        for name in ("refill", "copy"):
            probe(engine, name, grants=("--grant", "threads=2"))
    if stage >= 11:
        benchmark.verify(engine, model, V, FLAGS, run)
    if stage >= 12:
        ownership.verify(engine, work, V, FLAGS, run)
    if stage >= 13:
        thread_checks.verify(engine, model, V, FLAGS, run, compare, work)
    return len(samples)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    target = ROOT / "target" / "uploadpace"
    target.mkdir(parents=True, exist_ok=True)
    scope = f"{args.engine} + Rust through {args.through}"
    try:
        with tempfile.TemporaryDirectory(dir=target) as temp:
            count = verify(args.engine, args.through, Path(temp))
        print(f"complete {scope}, {count}/{count} workloads")
    except Exception as error:
        print(f"failed {scope}, incomplete due to {error}")
        raise


if __name__ == "__main__":
    main()
