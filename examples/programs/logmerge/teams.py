"""Check joined phases, logical job order and actual native fan-out."""
from pathlib import Path
import re
import subprocess as sp
import time

from oracle import script, replay


def joined_cases(existing):
    # Replay every previous heap and trace test, including script errors.
    # Only the mode word changes. Keep every byte of the expected answer.
    for name, data, answer in existing:
        mode, _, rest = data.partition(b" ")
        if mode in (b"heap", b"trace"):
            prefix = b"team " if mode == b"heap" else b"team-trace "
            yield "joined " + name, prefix + rest, answer

    fixture = Path(__file__).resolve().parent / "fixtures"
    yield "strict trace", (fixture / "team.in").read_bytes(), (fixture / "team.out").read_bytes()

    # Job 0 is silent through three rounds, 1 ends with two closed rows
    # to be returned, and job 2 produces both winners in one message.
    waits = [
        ("-", b"11 E x\n12 I y\n", b"2 W a\n  at ", b"@ 20\n"),
        ("-", None, b"entry\n1 W b\n@ 20\n", b""),
        ("-", "-", "-", "-"),
        (b"@ 20\n", "-", "-", "-"),
        (None, "-", None, None),
    ]
    for k in (1, 2, 4):
        for mode in ("sort-trace", "trace", "team-trace"):
            yield f"sparse {mode} {k}", script(waits, mode, k), replay(waits, k, True)

    # The last time tick must become eligible on end. Width one still
    # takes the same request path, and a round can have no replies with rows.
    edge = [(b"4294967295 E last\n@ 4294967295\n",), ("-",), (None,)]
    yield "max tick", script(edge, "team-trace", 1), replay(edge, 1, True)
    empty = [("-",)*4, (b"",)*4, (None,)*4]
    yield "no rows", script(empty, "team-trace", 1), replay(empty, 1, True)
    yield "invalid job count", b"team 0 5 2\n", b"script header\n"


def check_ir(path):
    text = path.read_text()
    assert text.startswith("valvalia-ir 1")
    functions = text.split("\nfn ")[1:]

    def find(name):
        matches = [i for i, body in enumerate(functions) if body.startswith('"' + name)]
        assert len(matches) == 1, (name, matches)
        return matches[0]

    # Follow the emitted numeric call targets. An unrelated parallel
    # function elsewhere in the binary would be insufficient evidence.
    path = [find("dispatch::run$"), find("$std::slice::par_for_each<"),
            find("$std::slice::par_chunks_mut_with<"), find("$std::slice::visit_chunks<")]
    for source, target in zip(path, path[1:]):
        assert re.search(rf"^@\S+ call \d+ {target}\b", functions[source], re.M), path
    visit = path[-1]
    arm = rf"@\S+ call \d+ {visit}\b[^\n]*"
    pair = re.search(rf"^(@\S+ par)\n{arm}\n{arm}$", functions[visit], re.M)
    assert pair, "missing paired recursive visits"
    print("paired visit", *path, pair.group(1))


def sample(binary, width, target):
    # Run without the compiler driver so the sampled PID is the actual ELF.
    # Regular files avoid blocking either side of a pipe while we sample.
    steps = [tuple(f"{i} E j{j}\n  frame\n@ {i+1}\n".encode() for j in range(4))
             for i in range(40)] + [(None,)*4]
    data = script(steps, "team", 4)
    expected = replay(steps, 4)
    repeats = 20
    inp, out = target / "load.in", target / "load.out"
    inp.write_bytes(data*repeats)
    status_peak = listed_peak = samples = 0
    with inp.open("rb") as source, out.open("wb") as dest:
        proc = sp.Popen([binary], stdin=source, stdout=dest)
        info = Path(f"/proc/{proc.pid}")
        deadline = time.monotonic() + 25
        try:
            while proc.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("native sample")
                try:
                    # Directory iteration can span the teardown of one
                    # visit and the launch of the next. Also sample the
                    # kernel's process count in a single status record.
                    status = (info / "status").read_bytes()
                    count = int(status.split(b"Threads:")[1].split()[0])
                    listed = len(list((info / "task").iterdir()))
                    status_peak = max(status_peak, count)
                    listed_peak = max(listed_peak, listed)
                    samples += 1
                except (FileNotFoundError, ProcessLookupError):
                    break
                time.sleep(0.0001)
            assert proc.wait(timeout=2) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    assert samples > 0 and status_peak >= 1 and listed_peak >= 1
    assert out.read_bytes() == expected*repeats
    print(f"native threads={width} samples={samples} status_peak={status_peak} "
          f"listed_peak={listed_peak} {repeats}/{repeats} complete")


def check(engine, compiler, ir, flags, grants, tests, compare, run, target, pipe_test):
    check_ir(ir)
    for width in (1, 2, 4):
        args = [ir, *flags, *grants, "--grant", f"threads={width}"]
        compare([compiler, "run", *args, "--engine", engine], tests)
        if engine == "native":
            binary = target / f"team-{width}"
            run([compiler, "build", *args, "-o", binary])
            pipe_test(binary, joined=True)
            sample(binary, width, target)
        print(f"{engine} threads={width} {len(tests)}/{len(tests)} complete")
