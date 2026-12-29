"""Exercise the same slot schedule under different assignments and grants."""
from collections import Counter
from pathlib import Path
import re
import subprocess
import time

import oracle

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"


def paired(ir):
    text = ir.read_text()
    assert text.startswith("valvalia-ir 1\n")
    assert 'fn "$std::slice::par_for_each<' in text
    pairs = []
    for body in text.split("\nfn "):
        if body.startswith('"$std::slice::visit_chunks<'):
            pairs += re.findall(r"(?m)^@\S+ par\n@\S+ call \d+ (\d+) .+\n@\S+ call \d+ \1 ", body)
    assert pairs, "missing paired calls in the worker traversal"
    print("paired slice calls in emitted IR", *pairs, flush=True)


def schedules():
    serial = (FIXTURES / "13-rounds.in").read_bytes()
    expected = (FIXTURES / "13-rounds.out").read_bytes()
    assert oracle.simulate(serial) == expected
    # Default is shared in the recorder and private queues in the Rust witness.
    for body in (serial, serial.replace(b"ledger\n", b"layout copy\nledger\n")):
        answer = oracle.simulate(body)
        for order in (b"serial", b"forward", b"reverse"):
            script = body.replace(b"workers serial", b"workers " + order)
            assert oracle.simulate(script) == answer
            yield order.decode(), script, answer
    # A cancelled waiting reply, then a cancelled completion. Neither
    # produced a packet to discard. Reuse slot zero in the following step.
    idle = b"video 1 1 24 1\nstream\nworkers serial\nledger\ntrace\nstats\n"
    idle += b"0a\nsave 1 1 3\nrace 1 1\nsave 2 1\nstep 1\nrace 1 2\n"
    idle += b"save 3 1\nstep 0\nstep 1\nstep 0\nstep 1\nend\n"
    answer = oracle.simulate(idle)
    assert b"shutdown 7 0 2 0 1 2\n" in answer
    for order in (b"serial", b"forward", b"reverse"):
        yield order.decode(), idle.replace(b"workers serial", b"workers " + order), answer
    # The delayed packet, wrong name and duplicate must all be rejected
    # even with a new assignment. Account for the extra workers line.
    stale = (FIXTURES / "08-stale.in").read_bytes()
    answer = (FIXTURES / "08-stale.out").read_bytes()
    answer = re.sub(rb"(?m)^error (\d+) ", lambda m: b"error %d " % (int(m[1])+1), answer)
    for order in (b"serial", b"forward", b"reverse"):
        script = stale.replace(b"stream\n", b"stream\nworkers " + order + b"\n")
        yield order.decode(), script, answer


def sample(exe, width, work, compare):
    # Only the built recorder is monitored. Use regular files so neither
    # pipe backpressure nor the compiler's own thread count enters the sample.
    lines = ["video 8 8 60 8", "stream", "workers forward", "stats"]
    lines.extend(bytes(range(i, i+64)).hex() for i in range(8))
    lines.extend(f"save {i} 8" for i in range(1, 5))
    unit = ("\n".join(lines) + "\nend\n").encode()
    repeats = 96
    assert len(unit)*repeats <= 131072
    source = work / "repeat.in"
    output = work / "repeat.out"
    source.write_bytes(unit * repeats)
    counts = Counter()
    with source.open("rb") as src, output.open("wb") as dst:
        with subprocess.Popen([exe], stdin=src, stdout=dst) as process:
            status = Path(f"/proc/{process.pid}/status")
            stop = time.monotonic() + 30
            try:
                while process.poll() is None:
                    if time.monotonic() >= stop:
                        raise TimeoutError(exe)
                    try:
                        info = status.read_bytes()
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    field = re.search(rb"(?m)^Threads:\s+(\d+)", info)
                    if field:
                        counts[int(field[1])] += 1
                    time.sleep(0.00025)
                assert process.wait(timeout=2) == 0
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    compare("repeated native output", oracle.simulate(unit)*repeats, output.read_bytes())
    assert counts
    print(f"native grant {width}, {repeats} captures, threads observed {dict(sorted(counts.items()))}",
          flush=True)


def check(v, options, grants, engine, work, rust, run, compare, combine):
    ir = work / "rounds.vvair"
    run([v, "ir", HERE / "main.vva", *options, "-o", ir])
    paired(ir)
    batch = list(schedules())
    data, expected = combine(batch)
    compare("scoped Rust", expected, run([rust], data))
    for width in (1, 2, 4):
        granted = [*grants, "--grant", f"threads={width}"]
        got = run([v, "run", ir, *options, "--engine", engine, *granted], data)
        compare(f"{engine} grant {width}", expected, got)
        assert oracle.unpack(oracle.reassemble(got), work) == 36
        if engine == "native":
            exe = work / f"native-{width}"
            run([v, "build", ir, *options, *granted, "-o", exe])
            sample(exe, width, work, compare)
        print(f"PASS {engine} threads={width} {len(batch)}/{len(batch)} schedules + scoped Rust",
              flush=True)
