"""Compare serial and parallel traces, then observe the native process on Linux."""
import re
import subprocess
import time
from pathlib import Path
import oracle

GRANTS = (1, 2, 4)
GROUPS = ("stops", "retries", "orders")


def emit(cmd, work, run):
    ir = work / "workers.vvair"
    run([cmd[0], "ir", *cmd[2:cmd.index("--engine")], "-o", ir])
    body = ir.read_text().split('fn "$std::slice::visit_chunks<', 1)[1].split("\nfn ", 1)[0]
    sites = re.findall(r"^(@\S+ par)\n@\S+ call .*\n@\S+ call ", body, re.MULTILINE)
    assert sites, "no paired calls in visit_chunks"
    print("visit_chunks", *sites, flush=True)
    return [*cmd[:2], ir, *cmd[3:]]


def workloads(group):
    serial, parallel, expected = [], [], []
    if group == "stops":
        batches = [oracle.prefixes(), oracle.cancels()]
    elif group == "retries":
        batches = [oracle.jams(), oracle.deliveries(), oracle.workers()]
    else:
        batches = []
        for slots in range(1, 5):
            for assignment in ("normal", "reverse"):
                for order in ("forward", "reverse", "rotate"):
                    args = (13, 17, 2, 1, 4)
                    line = f"plan {oracle.numbers(args)}\n"
                    serial.append(f"serial {slots} " + line)
                    parallel.append(f"parallel {slots} {assignment} {order} " + line)
                    expected.append(oracle.model(args)[0].encode())
    for data, answers in batches:
        for line in data.decode().splitlines(keepends=True):
            i = len(serial)
            slots = 1 + (i % 4)
            if line.startswith("serial "):
                _, count, line = line.split(" ", 2)
                slots = int(count)
            assignment = "reverse" if (i // 4) % 2 else "normal"
            order = ("rotate", "reverse", "forward")[i % 3]
            serial.append(f"serial {slots} " + line)
            parallel.append(f"parallel {slots} {assignment} {order} " + line)
        expected.append(answers)
    assert len(serial) == len(parallel) > 0
    return len(serial), "".join(serial + parallel).encode(), b"".join(expected)


def trace(slots, keys, reverse, order, stop):
    # A single tray with one sheet per section. Draw up the expected
    # dispatches from the agreed stopping point, including idle replies.
    args = (13, 4 * keys - 1, 1, 1, keys)
    assignment = "reverse" if reverse else "normal"
    prefix = f"trace parallel {slots} {assignment} {order} "
    _, clean = oracle.model(args)
    log = {
        "pause": clean[:keys],
        "cancel": [*clean[:2], "cancel"],
        "jam": [*clean[:keys], f"jam 13 {keys} B", "cancel"],
        "complete": clean,
    }[stop]
    line, report = oracle.replay(args, log)
    workers = list(range(slots))
    repeat = workers[::-1] if reverse else workers
    placement = (repeat * keys)[:keys]
    owned = [0] * slots
    for i, worker in enumerate(placement):
        report += f"assign 1 {i+1} 1 {worker} {owned[worker]}\n"
        owned[worker] += 1
    phases = [("prepare", "F"), ("printed", "F")]
    if stop != "cancel" or keys <= 2:
        phases.append(("prepare", "B"))
    if stop in ("jam", "complete"):
        phases.append(("printed", "B"))
    for version, (phase, side) in enumerate(phases, 1):
        delivery = workers
        if order == "reverse":
            delivery = workers[::-1]
        if order == "rotate":
            first = version % slots
            delivery = workers[first:] + workers[:first]
        for worker in delivery:
            count = owned[worker] if phase == "prepare" else 0
            report += f"deliver {version} {worker} {phase} {side} {count}\n"
    for worker in workers:
        attempts = (placement[:2] if stop == "cancel" else placement).count(worker)
        done = attempts if stop == "complete" else 0
        waiting = attempts - done - int(stop == "jam" and placement[-1] == worker)
        report += f"close {worker} {len(phases)} {owned[worker]} {attempts} {done} {waiting}\n"
    return prefix + line, report


def orders():
    cases = [
        trace(4, 7, True, "rotate", "complete"),
        trace(3, 5, False, "reverse", "cancel"),
        trace(4, 1, True, "forward", "pause"),
        trace(4, 3, True, "reverse", "jam"),
    ]
    return oracle.batch(cases)


def compare_group(command, group, run, compare):
    n, data, expected = workloads(group)
    if group == "orders":
        extra, trace_reports = orders()
        data += extra
        fix = Path(__file__).resolve().parent / "fixtures"
        compare("schedule errors", (fix / "schedule.out").read_bytes(),
                run(command, (fix / "schedule.in").read_bytes()))
    result = run(command, data)
    size = len(expected)
    serial, parallel, detail = result[:size], result[size:2*size], result[2*size:]
    compare("serial vs oracle", expected, serial)
    compare("parallel vs serial", serial, parallel)
    compare("worker trace", trace_reports if group == "orders" else b"", detail)
    print(group, n, "pairs", size, "bytes per route", len(detail), "trace bytes", flush=True)
    return n


def sample(cmd, work, run, compare):
    """Observe an ELF directly so compiler threads cannot affect the count."""
    args = (13, 256, 2, 1, 16)
    line = "parallel 4 reverse rotate plan " + oracle.numbers(args) + "\n"
    repetitions = 64
    source = work / "sample.in"
    output = work / "sample.out"
    binary = work / "sample"
    source.write_text(line * repetitions)
    expected = oracle.model(args)[0].encode() * repetitions
    flags = cmd[3:cmd.index("--engine")] + cmd[cmd.index("--engine") + 2:]
    run([cmd[0], "build", cmd[2], *flags, "-o", binary])
    samples = []
    with source.open("rb") as inp, output.open("wb") as out:
        proc = subprocess.Popen([binary], stdin=inp, stdout=out)
        try:
            deadline = time.monotonic() + 20
            status = Path("/proc") / str(proc.pid) / "status"
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("native observation")
                try:
                    with status.open() as f:
                        for row in f:
                            if row.startswith("Threads:"):
                                samples.append(int(row.split()[1]))
                                break
                except ProcessLookupError:
                    break
                except FileNotFoundError:
                    break
                time.sleep(0.0002)
            assert proc.wait(timeout=2) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    compare("native repeated plan", expected, output.read_bytes())
    assert samples
    print("sample", repetitions, "jobs", len(expected), "bytes", len(samples),
          "readings, peak", max(samples), "including caller", flush=True)


def check(suite, cmd, work, run, compare):
    if suite == "sample" and "native" not in cmd:
        raise ValueError("native sample requires native engine")
    cmd = emit(cmd, work, run)
    count = 0
    for grant in GRANTS:
        command = [*cmd, "--grant", f"threads={grant}"]
        if suite in ("all", "sample") and "native" in cmd:
            print("observing native grant", grant, flush=True)
            sample(command, work, run, compare)
            count += 1
        for group in GROUPS:
            if suite in ("all", f"threads-{grant}", f"threads-{grant}-{group}"):
                print("comparing", command[command.index("--engine")+1], "grant", grant,
                      flush=True)
                count += compare_group(command, group, run, compare)
    assert count
    return count
