"""Complete serial and parallel transcripts, IR evidence and Linux sampling."""
import os
from pathlib import Path
import re
import subprocess
import time

from check import (Case, HERE, WORK, A, B, pack, encode, bundle, frames, decoder_case,
                   install, live, report, trace_rounds, compare, program)


def outputs(parallel):
    def case(command, wanted):
        return Case(command, wanted, False)

    defer = "M" if parallel else "m"
    step = "W" if parallel else "T"
    original = bundle("AAAA,E")
    replacement = bundle("AAAAA")
    trace = frames(("a.js", 0, 0), ("a.js", 0, 3))
    yield case(install("base", original), live(0, original))
    for i in range(3):
        yield case(">" + pack(90+i, "base") + trace, live(i+1, original))
    yield case(defer + pack(90, 2, 2, 1), "queued 90 1 2")
    yield case(defer + pack(91, 4, 2, 1), "queued 91 1 2")
    yield case(defer + pack(91, 2, 2, 1), "queued 91 2 2")
    yield case(defer + pack(92, 2, 2, 0), "queued 92 1 2")
    yield case("V" + pack(91), "trace 91 base 2 0\nworker 0 2\nworker 1 2\nworker 2 1\n"
               "worker 3 1\nreply 1 0 2\nreply 2 0 2")
    yield case(install("replace", replacement), live(3, original, replacement))
    yield case("-" + pack(90), live(2, original, replacement))
    yield case("Y" + pack(91, 1, "base"), "error stale 1")
    yield case("Y" + pack(92, 1, "replace"), "error reply-build 92")
    yield case("Y" + pack(91, 1, "base"), "error missing-reply 1")
    final = ["0 a.ts 0 0", "unmapped"]
    yield case("Y" + pack(91, 2, "base"), report("91 base", final) + "\n" + live(1, original, replacement))
    yield case(step + pack(92, 2, 2, 10), "error missing-frame 1")
    yield case(step + pack(92, 2, 2, 11), "error reply-slot 0")
    yield case(step + pack(92, 2, 2, 1), report("92 base", final) + "\n" + live(0, replacement))
    yield case("Y" + pack(90, 1, "base"), "error not-pending 1")
    yield case("=", live(0, replacement))
    begin = "J" if parallel else "j"
    decode = "P" if parallel else "C"
    for t in trace_rounds():
        yield case((step + t.line[1:]) if t.line.startswith("T") else t.line, t.answer)
    for slots in range(1, 5):
        jobs = []
        for i in range(slots):
            lines = [[(0, *B, 2), (1,), (2, *A), (3, *A, 0)], [], [(0, *B, 1)]]
            n = len(encode(lines)[0])
            jobs.append((lines, [5, 0, 1], [0, 1, 1, 4, n] if i == 0 else [n]))
        t = decoder_case(jobs)
        yield case(decode + t.line[1:], t.answer)
        # The same slot may have ended before its sibling encounters an error.
        yield case(decode + pack(2) + bundle("A") + pack([1]) + bundle("AAAg") + pack([1, 3, 4]),
                   "largest 1\nslot 0\n0 0 1 0 more\n1 1 1 1 end\nabsolute 1\n0 0 0\n"
                   "slot 1\n0 0 1 0 more\n1 1 3 0 more\n2 3 4 0 more\n3 4 4 0 error unfinished 4")
        path = f"z{slots}"
        old = bundle("AAAAA,E")
        yield case(install(path, old), live(0, old))
        trace = frames(("a.js", 0, 1), ("a.js", 0, 3), ("a.js", 0, 1))
        no = 500 + slots
        yield case(">" + pack(no, path) + trace, live(1, old))
        yield case(step + pack(no, slots, 1, 1), f"pending {no} 1\n" + live(1, old))
        new = f"y{slots}"
        tables = [bundle("CAAAA", path=f"{chr(97+i)}.js") for i in range(slots)]
        wire = "".join(tables)
        incoming = pack(new, slots) + "".join(b + pack([0, 2, 5]) for b in tables)
        yield case(begin + incoming, f"staging {new} {slots}")
        yield case("A" + pack(new, 0), f"step 1 {slots} 0")
        yield case("A" + pack(new, 0), "error wrong-step 5")
        yield case("A" + pack("other", 1), "error wrong-stage 1")
        yield case("H" + pack(new, "a.js", 0), "error retired 1")
        yield case("=", live(1, old))
        yield case("A" + pack(new, 1), f"step 2 {slots} 0")
        yield case("A" + pack(new, 2), f"step 3 {slots} 0")
        yield case("A" + pack(new, 3), f"ready {new} 1\n" + live(1, old, wire))
        yield case("Z" + pack(new, "a.js", 4),
                   "line 0 4 2\n0 1 - unmapped\n1 4 0 0 a.ts 0 0 0 add\nunits 3 0 1")
        query = pack("a.js", 1, 0, 0, 0, 4)
        for cmd, build, span in [("K"+pack(no), path, "0 0 2"), ("H"+pack(new), new, "0 1 4")]:
            yield case(cmd + query, f"breakpoints {build} a.js\nranges 1\n{span} 0 add\nnames 1\n0 add")
        yield case(step + pack(no, slots, 2, 1),
                   report(f"{no} {path}", ["0 a.ts 0 0 0 add", "unmapped", "0 a.ts 0 0 0 add"])
                   + "\n" + live(0, wire))
        yield case("H" + pack(path) + query, "error retired 1")
        # Numbered frames cross all bundle routes in reverse order, with duplicates.
        fs = [(f"{chr(97+i)}.js", 0, j) for i in reversed(range(slots)) for j in [3, 3, 0]]
        no += 10
        yield case(">" + pack(no, new) + frames(*fs), live(1, wire))
        yield case(step + pack(no, slots, len(fs), 1),
                   report(f"{no} {new}", ["0 a.ts 0 0 0 add", "0 a.ts 0 0 0 add", "unmapped"] * slots)
                   + "\n" + live(0, wire))
    bad = begin + pack("fail", 2) + bundle("A") + pack([1]) + bundle("B", path="b") + pack([1])
    yield case(bad, "staging fail 2")
    yield case("A" + pack("fail", 0), "error negative-zero 0")
    yield case("=", live(0, wire))
    yield case(bad, "staging fail 2")
    yield case("X" + pack("fail", 0), "aborted")
    yield case("A" + pack("fail", 0), "error no-stage 1")


def ir():
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    path = WORK / "workers.vvair"
    subprocess.run([compiler, "ir", HERE / "main.vva", "--no-store", "--library-dir",
                    compiler.parent / "library", "-o", path], check=True, timeout=30)
    text = path.read_text()
    types = re.findall(r'^type "([^"]+)"', text, re.M)
    bodies = text.split('\nfn "')[1:]
    for kind in ["chunks::Worker", "delivery::Group"]:
        n = types.index(kind)
        for method in ["task::spawn", "slice::visit_chunks"]:
            match = [b for b in bodies if b.startswith("$std::" + method + "<")
                     and f";T=t{n};" in b.split('"')[0]]
            assert len(match) == 1, (kind, method, len(match))
            calls = re.findall(r'^@\S+ par\n@\S+ call \d+ (\d+).*\n@\S+ call \d+ (\d+)', match[0], re.M)
            assert len(calls) == 1, (kind, method, calls)
            print("IR", kind, method, *calls[0], flush=True)
    return path


def verify(engine, width):
    path = ir()
    serial = list(outputs(False))
    parallel = list(outputs(True))
    assert [t.answer for t in serial] == [t.answer for t in parallel]
    compare(program(engine, path) + ["--grant", "threads=1"], serial)
    for grant in [width] if width else [1, 2, 4]:
        compare(program(engine, path) + ["--grant", f"threads={grant}"], parallel)
        print(f"PASS {engine} grant={grant} slots=1..4 {len(parallel)} serial and parallel replies", flush=True)


def sample(width):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    lines = [[(i, *A) for i in range(32)]]
    n = len(encode(lines)[0])
    jobs = [(lines, [32], list(range(0, n, 10)) + [n])] * 4
    fixture = decoder_case(jobs)
    copies = 96
    batch = (("P" + fixture.line[1:] + "\n") * copies).encode()
    expected = ((fixture.answer + "\n.\n") * copies).encode()
    for grant in [width] if width else [1, 2, 4]:
        exe = WORK / f"sample-{grant}"
        subprocess.run([compiler, "build", HERE / "main.vva", "--no-store", "--library-dir",
                        compiler.parent / "library", "--grant", "input", "--grant", "out",
                        "--grant", f"threads={grant}", "-o", exe], check=True, timeout=30)
        data, result = WORK / "sample.in", WORK / "sample.out"
        data.write_bytes(batch)
        with data.open("rb") as src, result.open("wb") as out:
            proc = subprocess.Popen([exe], stdin=src, stdout=out)
            peak = 0
            deadline = time.monotonic() + 15
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError(exe)
                    try:
                        peak = max(peak, len(os.listdir(f"/proc/{proc.pid}/task")))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0001)
                assert proc.wait(timeout=2) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        assert result.read_bytes() == expected
        print(f"PASS native grant={grant} slots=4 peak_tasks={peak} {copies} replies checked", flush=True)
