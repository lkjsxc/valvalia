"""One input stream and an exact, nonempty answer for each line."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / "target" / "fencecross"
FIX = HERE / "fixtures"


def written(name):
    lines = (FIX / f"{name}.in").read_text().splitlines()
    outputs = (FIX / f"{name}.out").read_text().splitlines()
    assert lines and len(lines) == len(outputs)
    yield from zip(lines, outputs, strict=True)


def cases(through, full=False):
    yield from written("route")
    if through >= 2:
        yield from written("cross")
    if through >= 3:
        yield from oracle.edge_cases(full)
    if through >= 4:
        yield from oracle.yard_cases()
    if through >= 5:
        yield from oracle.visit_cases(full)
    if through >= 6:
        yield from written("dwell")
        yield from oracle.dwell_cases()
    if through >= 7:
        yield from oracle.questions()
    if through >= 8:
        yield from oracle.index_cases()
    if through >= 9:
        yield from oracle.live_cases()
    if through >= 10:
        yield from oracle.correction_cases()
    if through >= 11:
        for _, src, want in oracle.workloads():
            yield src, want
        yield from oracle.cover_cases()
        if full:
            yield from oracle.mixed_cases()

    if through >= 12:
        start = "live 3 1 z one + -1 -1 1 1 "
        yield start + "cut fix 1 501 2 finish", "error 14 range"
        yield start + "fix 1 1 2 finish", "error 11 finish"
        yield start + "cut fix 0 0 0 finish", "batch 0|rejected 0|finish|total one 0/1 0 - - 0"
    if through >= 13:
        yield from oracle.thread_cases(full)


def limits():
    base = "parse 1 1 z a + 0 0 1 1"
    yield base + "".join(f" p {i} 1 1" for i in range(513)) + " finish", "error 2059 samples"
    yield base + " + 0 0 1 1" * 256 + " finish", "error 1286 rectangles"
    names = [chr(97+i//26) + chr(97+i%26) for i in range(65)]
    yield "parse 1 1" + "".join(f" z {n} + 1 1 2 2" for n in names) + " finish", "error 452 zones"
    yield "parse 1 1" + "".join(f" b {i+1}" for i in range(17)), "error 36 bins"
    live = base.replace("parse", "live")
    yield live + " cut" * 129 + " finish", "error 139 batches"
    yield live + " cut fix 1 1 1" * 17 + " finish", "error 92 corrections"
    yield "a" * 32769, "error 0 length"


def command(engine, threads=None):
    if engine == "rust":
        return [str(TARGET / "reference")]
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    cmd = [str(compiler), "run", str(HERE / "main.vva"), "--no-store",
            "--library-dir", str(compiler.parent / "library"), "--engine", engine,
            "--grant", "input", "--grant", "out"]
    if threads is not None:
        cmd += ["--entry", "threaded", "--grant", f"threads={threads}"]
    return cmd


def verify(label, args, rows):
    assert rows
    src = "".join(line + "\n" for line, _ in rows).encode()
    expected = "".join(ans + "\n" for _, ans in rows).encode()
    result = subprocess.run(args, input=src, stdout=subprocess.PIPE, timeout=600)
    actual = result.stdout.splitlines()
    ok = sum(a.decode() == b for a, (_, b) in zip(actual, rows))
    details = (f"{label} expected={len(rows)} completed={len(actual)} matched={ok} "
               f"missing={max(0,len(rows)-len(actual))}")
    if result.returncode or result.stdout != expected:
        for i, (line, answer) in enumerate(rows):
            if i >= len(actual) or actual[i].decode() != answer:
                print(f"row {i+1} {line[:500]}\nwant {answer[:1000]}\ngot {actual[i:i+1]!s:.1000}",
                      file=sys.stderr)
                break
        raise SystemExit(f"{details} failed status={result.returncode}")
    print(f"{details} complete", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native", "rust"])
    p.add_argument("--through", required=True, type=int, choices=range(1, 14))
    p.add_argument("--threads", type=int, choices=(1, 2, 4), default=2)
    p.add_argument("--slots-only", action="store_true")
    p.add_argument("--limits", action="store_true")
    p.add_argument("--overflow", action="store_true")
    p.add_argument("--full", action="store_true")
    p.add_argument("--routes-only", action="store_true", help="run compiler probes separately")
    args = p.parse_args()
    TARGET.mkdir(parents=True, exist_ok=True)
    threads = args.threads if args.through >= 13 else None
    if args.slots_only:
        assert threads is not None
        rows = list(oracle.thread_cases(args.full))
    else:
        rows = list(cases(args.through, args.full))
    if args.limits:
        rows.extend(limits())
    if args.overflow:
        assert args.through >= 6
        # Over 12,000 visits. Even a 90-byte visit plus event group
        # exceeds the reply limit, with no need to retain a giant fixture.
        zones = {chr(97+i//26) + chr(97+i%26): [oracle.SQUARE] for i in range(64)}
        line = oracle.spec("trace", zones)
        line += oracle.samples([(6*i, 3 if i % 2 else -1, 1) for i in range(201)])
        rows.append((line + " finish", "error 1 output"))
    label = f"{args.engine} stage={args.through}"
    if threads is not None and args.engine != "rust":
        label += f" threads={threads}"
    verify(label, command(args.engine, threads), rows)
    if args.through >= 12 and not (args.routes_only or args.slots_only):
        import mistakes
        for name in mistakes.PAIRS:
            if args.engine != "rust" or name != "join":
                for bad in (False, True):
                    mistakes.one(args.engine, name, bad)


if __name__ == "__main__":
    main()
