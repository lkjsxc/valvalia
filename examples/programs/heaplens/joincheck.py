"""Compare three assignments, including joins after empty worker replies."""
from contextlib import ExitStack
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import speed
from oracle import Graph, subsets


def commands(g, name):
    for omit in subsets(g.roots):
        rounds, _, _ = g.costs(g.answer(omit))
        names = " ".join(sorted(omit))
        limits = [rounds]
        if name == "join":
            limits.append(rounds - 1)
        for limit in limits:
            yield f"limit {limit} {names}", g.limited(omit, limit) + g.shutdown(omit, limit)
    if name == "join":
        yield "limit 0", "unfinished 0\n" + g.shutdown([], 0)
        yield "limit 5 unknown", "error unknown-root\n"
        for fault in ("duplicate", "missing"):
            yield f"fault {fault}", f"error {fault}\n" + g.shutdown([], 1)


def matrix(fixture):
    blocks = []
    answers = []
    count = 0
    for name in ("join", "weak", "late", "diamond"):
        text = fixture(name)
        g = Graph(text)
        queries = ""
        expected = ""
        for command, result in commands(g, name):
            for mapping in ("serial", "forward", "reverse"):
                queries += f"\n?joined {mapping} {command}"
                expected += result
                count += 1
        blocks.append(text + queries)
        answers.append(expected + ".\n")
    return "\n---\n".join(blocks), "".join(answers), count


def live_tasks(tasks, tids):
    # A scan can span successive siblings. Open all stat files first so
    # the tasks still live when read necessarily overlapped at the last
    # open, even if Linux reuses a TID. PF_EXITING precedes CHILD_CLEARTID,
    # which lets the caller join and start its next sibling.
    with ExitStack() as stack:
        stats = []
        for tid in tids:
            try:
                stats.append(stack.enter_context((tasks / tid / "stat").open("rb")))
            except (FileNotFoundError, ProcessLookupError):
                continue
        live = 0
        for stat in stats:
            try:
                # Field 9 (flags), after the parenthesized command in field 2.
                flags = int(stat.read().rsplit(b")", 1)[1].split()[6])
            except ProcessLookupError:
                continue
            if not flags & 0x4:  # PF_EXITING
                live += 1
        return live


def sample(exe, width, fixture):
    # Avoid blocking behind a full output pipe while sampling.
    text = fixture("join")
    g = Graph(text)
    repetitions = 96
    payload = text + "\n?joined forward limit 5" * repetitions
    answer = (g.limited([], 5) + g.shutdown([], 5)) * repetitions + ".\n"
    with tempfile.TemporaryFile(dir=exe.parent) as src, tempfile.TemporaryFile(dir=exe.parent) as out:
        src.write(payload.encode())
        src.seek(0)
        with subprocess.Popen([exe], stdin=src, stdout=out, stderr=subprocess.PIPE) as p:
            peak = 0
            samples = 0
            excess = 0
            deadline = time.monotonic() + 25
            try:
                tasks = Path("/proc") / str(p.pid) / "task"
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError("sampling")
                    try:
                        tids = os.listdir(tasks)
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    peak = max(peak, len(tids))
                    samples += 1
                    if len(tids) > width:
                        excess += 1
                        # A serial grant cannot start even a short-lived sibling.
                        live = len(tids) if width == 1 else live_tasks(tasks, tids)
                        if live > width:
                            raise AssertionError(f"grant {width} exceeded by {live} live tasks")
                    if p.poll() is not None:
                        break
                    time.sleep(0.0001)
            finally:
                if p.poll() is None:
                    p.kill()
                _, errors = p.communicate(timeout=5)
        out.seek(0)
        if p.returncode or errors or not peak:
            raise AssertionError((width, peak, p.returncode, errors))
        if out.read() != answer.encode():
            raise AssertionError(f"grant {width} sampled output mismatch")
    print(f"native grant {width} observed peak {peak} samples {samples} "
          f"above grant {excess} repeats {repetitions}", flush=True)


def verify_ir(ir):
    pairs = re.findall(rb"^@[^ ]+ par$", ir.read_bytes(), re.M)
    if not pairs:
        raise AssertionError("parallel call missing from IR")
    print("paired IR", len(pairs), pairs[:2], flush=True)


def check(engine, width, ir, grants, rust, fixture, run, compare):
    verify_ir(ir)
    data, expected, n = matrix(fixture)
    compare("scoped Rust", run([rust], data), expected)
    command = speed.command(engine, ir, [*grants, "--grant", f"threads={width}"])
    compare(f"{engine} threads={width}", run(command, data), expected)
    extra, wanted, m = inspections(fixture)
    compare(f"inspections {engine} threads={width}", run(command, extra), wanted)
    print(f"inspections {m}/{m} against Python", flush=True)
    plans_data, plans_output, p = plans(fixture)
    compare(f"release {engine} threads={width}", run(command, plans_data), plans_output)
    print(f"release {p}/{p} against Python", flush=True)
    if engine == "native":
        sample(command[0], width, fixture)
    print(f"complete {engine} grant {width} and scoped Rust {n}/{n} joined queries", flush=True)


def inspections(fixture):
    blocks = []
    answers = []
    count = 0
    for name, targets, removed in [
            ("join", [5, 7], "doc"),
            ("reroute", [4], "doc"),
            ("diamond", [1], "a"),
            ("weak", [3], "doc")]:
        text = fixture(name)
        g = Graph(text)
        queries = ""
        expected = ""
        cases = [("compare " + removed, g.compare([removed])),
                 ("class Buffer", g.group("Buffer", [])),
                 ("class Buffer " + removed, g.group("Buffer", [removed])),
                 ("savings " + " ".join(sorted(g.roots)), g.savings(g.roots))]
        for k in targets:
            for omit in [[], [removed]]:
                cases.append((f"inspect {k} " + " ".join(omit), g.inspect(text, k, omit)))
        if name == "weak":
            cases.append(("switch doc cache", "rejected query\nrejected step\n"
                          + g.workers(["cache"]) + "restored\n" + g.workers()))
            cases.append(("inspect 4", "error target\n"))
        for command, result in cases:
            for mapping in ("serial", "forward", "reverse"):
                queries += f"\n?joined {mapping} {command}"
                expected += result
                count += 1
        blocks.append(text + queries)
        answers.append(expected + ".\n")
    return "\n---\n".join(blocks), "".join(answers), count


def plans(fixture):
    blocks = []
    answers = []
    count = 0
    for name, targets in [
            ("document", [(30, []), (30, ["doc"])]),
            ("weak", [(3, []), (3, ["cache"])]),
            ("diamond", [(4, []), (5, [])]),
            ("pairs", [(5, []), (6, ["a", "c", "d"])])]:
        text = fixture(name)
        g = Graph(text)
        cases = [(f"release {target} 32 " + " ".join(allowed), g.release(target, allowed))
                 for target, allowed in targets]
        if name == "document":
            cases.extend([("release 30 2", "unfinished trials\n"),
                          ("release 30 3", g.release(30)),
                          ("release 30 1025", "error trials\n"),
                          ("release 30 0", "error trials\n"),
                          ("release 70 1", "error target\n"),
                          ("release 30 1 invalid", "error unknown-root\n")])
        if name == "pairs":
            cases.extend([("release 5 6", "unfinished trials\n"),
                          ("release 5 7", g.release(5))])
        commands = ""
        expected = ""
        for command, result in cases:
            for mapping in ("serial", "forward", "reverse"):
                commands += f"\n?joined {mapping} {command}"
                expected += result
                count += 1
        blocks.append(text + commands)
        answers.append(expected + ".\n")
    return "\n---\n".join(blocks), "".join(answers), count
