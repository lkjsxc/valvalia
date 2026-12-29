"""Check the actual paired IR, result matrix, and native Linux task counts."""
import os
from pathlib import Path
import re
import subprocess
import time

from oracle import lcov, replay

HERE = Path(__file__).resolve().parent
WIDTHS = (1, 2, 4)
STEPS = "100 retry.diff steps.jobs steps.plan"


def close(attempts, peak, *, stale=0, partial=0, discarded=0, expired=0):
    return (f"stale {stale} peak {peak}\nshutdown {attempts} partial {partial} "
            f"discarded {discarded} expired {expired} live 0 staged 0\n")


def snapshots():
    a = [("", "f", {4: 1, 5: 0})]
    b = [("", "f", {4: 0, 5: 1})]
    d = [("", "g", {1: 1}), ("unit", "f", {4: 0, 5: 2})]
    zero = [("", "f", {4: 0, 5: 0})]
    events = [("A", 1, a), ("B", 1, b), ("C", 1, []), ("D", 1, d),
              ("A", 2, "7 end"), ("A", 3, zero)]
    return replay([("f", 4), ("f", 5)], events, 100, {})


def steps_answer():
    # B and both records of D are staged before B can publish.
    peak = 49 + 33 + 53
    return snapshots() + close(6, peak, partial=1, discarded=1)


def add_cases(t):
    t.case("x" * 4097, "error 0 length\n")
    t.case("cover 50 missing missing manifest", "error 0 command\n")
    t.case("patch retry.diff", "+ f 4\n+ f 5\n")
    t.case("serial " + STEPS, steps_answer())
    # The overflowing second DA must preserve both of A's older records.
    # Retry that version successfully, repeat, conflict, then arrive late.
    joined_retries(t)
    for policy, problem in [("normal", "0 open"), ("late", "0 cancel")]:
        name = "missing.info" if policy == "normal" else "a.info"
        plan = t.put(f"A 1 {name} | 128 0 {policy}\n")
        t.case(f"serial 100 retry.diff retry.jobs {plan}",
               replay([("f", 4), ("f", 5)], [("A", 1, problem)], 100, {})
               + close(1, 0, expired=int(policy == "late")))
    t.case(f"serial 100 retry.diff retry.jobs {t.put('')}", close(0, 0))


def joined_retries(t):
    multi = [("", "f", {4: 1, 5: 0}), ("alt", "f", {4: 0, 5: 2})]
    b = [("", "f", {4: 0, 5: 1})]
    over = [("", "f", {4: 0, 5: 2**32 - 1})]
    zero = [("", "f", {4: 0, 5: 0})]
    events = [("A", 1, multi), ("B", 1, b), ("A", 2, over), ("A", 2, zero),
              ("A", 2, zero), ("A", 2, multi), ("A", 1, multi)]
    waves = [f"{job} {version} {t.put(lcov(table))} | 19 0 normal\n"
             for job, version, table in events]
    plan = t.put("-\n".join(waves))
    answers = replay([("f", 4), ("f", 5)], events, 100, {"A": "unit", "B": "browser"})
    t.case(f"serial 100 retry.diff jobs {plan}", answers + close(len(events), 49 + 52))


def grants(root, width):
    return ["--grant", "input", "--grant", f"files={root}", "--grant", "out",
            "--grant", f"threads={width}"]


def emit(root, run):
    v = Path(os.environ["VALVALIA_COMPILER"])
    ir = root / "main.vvair"
    run([v, "ir", HERE / "main.vva", "--no-store", "--library-dir", v.parent / "library", "-o", ir])
    text = ir.read_text()
    pairs = re.findall(r"(?m)^@\S+ par\n@\S+ call .+\n@\S+ call .+$", text)
    assert text.startswith("valvalia-ir 1") and pairs
    print("fresh IR", ir.stat().st_size, "bytes,", len(pairs), "paired calls", flush=True)
    return ir


def sample(root, ir, width, run, compare):
    v = Path(os.environ["VALVALIA_COMPILER"])
    elf = root / f"sample{width}"
    run([v, "build", ir, "--no-store", "--library-dir", v.parent / "library", "-o", elf,
         *grants(root, width)])
    repeat = 80
    inputs = root / "stress.in"
    outputs = root / "stress.out"
    inputs.write_text(("mirror " + STEPS + "\n") * repeat)
    expected = root / "stress.expected"
    expected.write_text((steps_answer() + ".\n") * repeat)
    peak = polls = overlap = reported = 0
    with inputs.open("rb") as src, outputs.open("wb") as dst:
        p = subprocess.Popen([elf], stdin=src, stdout=dst)
        try:
            tasks = Path("/proc") / str(p.pid) / "task"
            end = time.monotonic() + 45
            while p.poll() is None:
                if time.monotonic() > end:
                    raise TimeoutError(elf)
                try:
                    first = set(os.listdir(tasks))
                    peak = max(peak, len(first))
                    stat = (tasks.parent / "stat").read_text().rsplit(")", 1)[1].split()
                    reported = max(reported, int(stat[17]))
                    overlap = max(overlap, len(first.intersection(os.listdir(tasks))))
                    polls += 1
                except (FileNotFoundError, ProcessLookupError):
                    break
                time.sleep(0.0002)
            assert p.wait(timeout=5) == 0
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
    compare(expected, outputs.read_bytes())
    assert peak >= 1
    print(f"native grant {width}, {repeat} repetitions, {polls} samples, peak Linux tasks {peak}, "
          f"stat {reported}, same TIDs across two reads {overlap}",
          flush=True)


def verify(t, ir, engine, run, compare):
    root = t.root
    expected = root / "scoped.expected"
    expected.write_text(snapshots())
    compare(expected, run([root / "witness", "--scoped", root]))
    v = Path(os.environ["VALVALIA_COMPILER"])
    commands = []
    answers = []
    for command, answer in zip(t.commands, t.expected):
        if command.startswith("serial "):
            for route in ("parallel", "mirror"):
                commands.append(route + " " + command.split(" ", 1)[1])
                answers.append(answer)
    expected = root / "joined.expected"
    expected.write_text("".join(answers))
    for width in WIDTHS:
        result = run([v, "run", ir, "--no-store", "--library-dir", v.parent / "library",
                      "--engine", engine, *grants(root, width)],
                     input="".join(commands).encode(), timeout=180)
        compare(expected, result)
        print(engine, "grant", width, len(commands), "joined schedules matched", flush=True)
        if engine == "native":
            sample(root, ir, width, run, compare)
