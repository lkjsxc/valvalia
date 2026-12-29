"""Exercise the same workload on every schedule, engine and thread budget."""
from pathlib import Path
import re
import subprocess
import time

from oracle import Model, archive, command


def paired(ir):
    text = ir.read_text()
    assert text.startswith("valvalia-ir 1\n")
    # Match the two adjacent call arms of each par. Distinct recursive
    # callees distinguish the two monomorphizations of par_for_each.
    pairs = re.findall(r"(?m)^@\S+ par\n@\S+ call \d+ (\d+) .*\n@\S+ call \d+ (\d+) ", text)
    assert len({a for a, b in pairs if a == b}) >= 2, pairs
    print("paired IR calls", pairs)


def schedules(disagreements):
    damaged = archive(b"ABCD", 2, 1, [0, 1, 2])
    stalled = archive(b"ABCD", 2, 1, range(4))
    chain = archive(b"123456789", 3, 1, [0, 1, 4, 5, 8])
    invalid = list(disagreements())
    frames = [damaged, chain, archive(b"x", 1, 1, [0]), archive(b"", 1, 1),
              archive(bytes(range(97)), 3, 16, [0, 1, 4, 5, 8]),
              archive(b"ABCD", 2, 1, [0, 1]).replace("R 0 03", "R 0 00"),
              *invalid]
    for workers in (1, 2, 3, 4):
        for frame in frames:
            yield frame, "audit", workers, "", Model(frame).restore(audit=True)
        m = Model(stalled)
        m.restore(audit=True)
        m.log.append("error 1 size")
        m.cells[0, 0] = b"A"
        yield stalled, "audit", workers, "U 0 0 0041\nU 0 0 41\n", m.restore(audit=True)
        yield stalled, "audit", workers, "Q\n", Model(stalled).restore(audit=True) + "abandoned\n"
        for frame in (damaged, chain, invalid[3]):
            m = Model(frame)
            offers, _ = m.scan()
            yield frame, "stop", workers, "", m.text() + f"counts 0 0 {len(offers)}\n"
        for mode, reason in [("stale", "stale"), ("omit", "missing"), ("foreign", "source"),
                             ("repeat", "duplicate"), ("redirect", "position"), ("alter", "value")]:
            offers, _ = Model(damaged).scan()
            n = len(offers) + int(mode == "repeat")
            yield damaged, mode, workers, "", f"reply {reason}\ncounts 0 0 {n}\n"
        failures = "".join("refused " + why + "\n" for why in
                           ("duplicate", "stale", "missing", "value", "coordinate", "missing"))
        expected = Model(damaged).restore()
        for i in (2, 3):
            expected = expected.replace(f"round {i}", failures + f"retry\nround {i}")
        yield damaged, "retry", workers, "", expected


def grants(threads):
    return ["--grant", "input", "--grant", "out", "--grant", f"threads={threads}"]


def matrix(run, compare, cmd, disagreements, threads):
    tests = list(schedules(disagreements))
    expected = "".join(result for *_, result in tests)
    serial = None
    for schedule in ("serial", "parallel", "reverse", "rotate"):
        data = "".join(command(frame, f"{mode} {workers} {schedule}") + follow
                       for frame, mode, workers, follow, _ in tests)
        label = f"{schedule} threads={threads}"
        actual = run([*cmd, *grants(threads)], data, timeout=120)
        compare(label, actual, expected)
        if serial is None:
            serial = actual
        else:
            compare(label + " against serial", actual, serial)
        print("PASS", label, len(tests), "scenarios", len(actual), "output bytes")


def live(task):
    # Linux can clear a joined worker's TID before removing its task entry.
    # Even state R can have PF_EXITING set. Flags are stat field 9, and
    # the parenthesized name in field 2 can itself contain spaces and ')'.
    try:
        stat = (task / "stat").read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return False
    flags = int(stat.rsplit(b") ", 1)[1].split()[6])
    return not (flags & 0x00000004)  # PF_EXITING


def observe(run, compare, builder, work, threads):
    exe = work / f"native-{threads}"
    run([*builder, *grants(threads), "-o", exe])
    frame = archive(b"123456789", 3, 1, [0, 1, 4, 5, 8])
    repeat = 256
    source, output = work / "sample.in", work / "sample.out"
    source.write_text(command(frame, "audit 4 rotate") * repeat)
    expected = Model(frame).restore(audit=True) * repeat
    peak = raw_peak = samples = 0
    observation_error = None
    with source.open() as stdin, output.open("w") as stdout:
        proc = subprocess.Popen([exe], stdin=stdin, stdout=stdout, stderr=subprocess.PIPE)
        tasks = Path(f"/proc/{proc.pid}/task")
        deadline = time.monotonic() + 30
        try:
            while proc.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("thread sample")
                try:
                    # Finish the listing first. All surviving tasks, including
                    # the caller, coexisted at the end of that listing.
                    listed = list(tasks.iterdir())
                    raw_peak = max(raw_peak, len(listed))
                    count = sum(live(task) for task in listed)
                except (FileNotFoundError, ProcessLookupError):
                    break
                except OSError as exc:
                    observation_error = exc
                    break
                if count:
                    peak = max(peak, count)
                    samples += 1
                time.sleep(0.0005)
            _, errors = proc.communicate(timeout=max(0, deadline - time.monotonic()))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            print(f"native threads={threads} observed peak={peak} samples={samples} "
                  f"archives={repeat} exit={proc.returncode} raw_peak={raw_peak}", flush=True)
    assert proc.returncode == 0 and not errors, (proc.returncode, errors)
    compare("sampled executable", output.read_text(), expected)
    if observation_error is not None:
        raise AssertionError(f"thread observation failed: {observation_error}") from observation_error
    assert samples, "no live tasks observed"
    assert peak <= threads, (threads, peak)


def sender(run, compare, cmd):
    data = bytes(range(256)) * 64
    for supplied, args, want in [
        (b"", "1 1", archive(b"", 1, 1)),
        (b"\x00\xff\x0aAB", "2 1", archive(b"\x00\xff\x0aAB", 2, 1)),
        (data[:35], "2 16", archive(data[:35], 2, 16)),
        (data, "32 16", archive(data, 32, 16)),
        (data + b"!", "32 16", "error 1 length\n"),
        (b"ABC", "2 1 1 1", "U 1 1 00\n"),
        (data[:35], "2 16 1 0", "U 1 0 202122" + "00"*13 + "\n"),
        (b"ABC", "2 1 0 0", "U 0 0 41\n"),
        (b"ABCDEF", "3 1 0 0 0 1", "U 0 0 41\nU 0 1 42\n"),
        (b"ABCDEF", "3 1 1 2 0 0", "U 1 2 46\nU 0 0 41\n"),
        (b"ABCDEF", "3 1 0 0 0 0", "error 2 duplicate\n"),
        (b"ABCDEF", "3 1 0 0 2 0", "error 2 coordinate\n"),
        (b"ABCDEF", "3 1 0 0 1", "error 1 arguments\n"),
        (b"ABC", "2 1 0 2", "error 1 coordinate\n"),
        (b"", "1 1 0 0", "error 1 coordinate\n"),
        (b"", "0 16", "error 1 dimensions\n"),
        (b"", "2", "error 1 arguments\n"),
    ]:
        compare("binary sender " + args, run([*cmd, "--", *args.split()], supplied), want)
    print("PASS raw sender including 16384 bytes, overflow and padded supplies")


def boundaries(run, compare, cmd):
    from requests_test import plans
    items = list(plans())
    data, want = ("".join(chunk) for chunk in zip(*items))
    compare("shortest requests", run(cmd, data), want)
    print("PASS minimum requests", len(items), "sessions")
    maximum = archive(bytes(range(256)) * 4, 32, 1, [0, 31, 1023])
    compare("last position and line",
            run(cmd, command(maximum, "audit 4 rotate")), Model(maximum).restore(audit=True))
    header = "G 1 1 1 1\n"
    for data, want in [
        (header + "D 0 0 ?", "error 2 truncated\n"),
        (header + "D 0 0 ?\n", "error 3 truncated\n"),
        (header + "x"*33001 + "\n", "error 2 limit\n"),
        ("P " + "a"*32999, "error 1 limit\n"),
        (header + "D 0 0 ?\n"*1089, "error 1090 limit\n"),
        ("G 1 1 1 1 restore 2 random\n.\n", "error 1 schedule\n"),
    ]:
        compare("framing", run(cmd, data), want)
    print("PASS frame limits, truncation, invalid schedule and line 63")
