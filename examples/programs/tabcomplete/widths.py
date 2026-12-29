"""Run the same owner schedules through serial and scoped provider dispatch."""
from pathlib import Path
import re
import subprocess
import sys
import time
import scripts


def schedules(api):
    # Include all earlier session tests, in particular changed catalogs,
    # cancelled batches, application checks and empty or retired slots.
    for family in (scripts.rounds, scripts.typing, scripts.revisions, scripts.applications):
        yield from family(api)
    x = api.commands
    jobs = [(8, "early", x("ab", "ax", "abb")), (2, "late", x("a", "xb", "ab", "ab"))]
    base = api.plain("ab")
    swap, reverse, close = ("w", None), ("r", None), ("z", None)
    deliver = ("d", None)
    for start in ([], [swap], [reverse], [reverse, swap]):
        yield scripts.serial(api, jobs, base, 1, start + [
            ("f", (0, 0)), ("f", (1, 0)), swap, ("g", (0, 2)), reverse,
            deliver, ("p", 2), ("a", (1, 0, "ab", 1)), close])
    yield scripts.serial(api, jobs, base, 1, [
        reverse, ("g", (2, 3)), ("c", None), deliver,
        ("n", (api.plain("a"), 1)), swap, ("p", 4), deliver, close])
    yield scripts.serial(api, jobs, base, 1, [
        ("h", 1), ("x", (2, "changed", x("ab", "acb"))),
        swap, ("p", 1), reverse, deliver, ("p", 3), close])
    yield scripts.serial(api, [jobs[0], (6, "empty", [])], base, 1, [
        ("p", 0), swap, ("p", 1), reverse, ("p", 2), close])
    four = jobs + [(4, "quoted", x('a"b', "a b", "a\\b")), (1, "empty", [])]
    quoted = api.Line().word(("q", "ab"))
    yield scripts.serial(api, four, quoted, 2, [
        ("f", (0, 1, 1, 0)), swap, reverse, ("p", 1), ("p", 4), close])
    yield scripts.serial(api, jobs, base, 1, [
        ("h", 4), ("o", 8), ("p", 1), ("o", 8), ("o", 0), ("o", 2),
        ("a", (1, 0, "ab", 1)), ("u", None), ("d", None), swap, ("p", 4), close])
    bad = api.frame("S", "ab", 1, jobs) + "1:f"
    yield bad + "1:1:", f"error budgets {len(bad)}\n"
    bad = api.frame("S", "ab", 1, jobs) + "2:z"
    yield bad + "p1:", f"error closed {len(bad)}\n"
    yield api.frame("S", "ab", 1, jobs) + "1:n2:3:a\\b", "error split 2\n"


def replay(api, engine):
    ir = api.TMP / "completion.vvair"
    api.execute([api.COMPILER, "ir", api.HERE / "main.vva", *api.LIB, "-o", ir])
    sites = []
    for line in ir.read_text().splitlines():
        if line.startswith("fn "):
            name = line.split('"')[1].split("<")[0]
        if re.fullmatch(r"@\S+ par", line):
            sites.append((name, line))
    assert any(n == "$std::task::spawn" for n, _ in sites), sites
    assert any(n == "$std::slice::visit_chunks" for n, _ in sites), sites
    print("paired calls", sites, flush=True)
    tests = list(schedules(api))
    serial = "".join(s + "\n" for s, _ in tests).encode()
    threaded = "".join("T" + s[1:] + "\n" for s, _ in tests).encode()
    expected = "".join(reply + ".\n" for _, reply in tests).encode()
    (api.TMP / "threaded.in").write_bytes(threaded)
    (api.TMP / "threaded.expected").write_bytes(expected)
    reference = api.execute(api.command(engine, ir) + ["--grant", "threads=1"], serial)
    api.compare("serial", reference, expected)
    live = list(scripts.live(api))
    commands = "".join(line + "\n" for line, _ in live).encode()
    output = "".join(reply + ".\n" for _, reply in live).encode()
    api.compare("live inputs", commands, (api.HERE / "live.in").read_bytes())
    api.compare("live outputs", output, (api.HERE / "live.out").read_bytes())
    for width in (1, 2, 4):
        actual = api.execute(api.command(engine, ir) + ["--grant", f"threads={width}"], threaded + commands)
        api.compare(f"{engine} grant {width}", actual, reference + output)
        print(f"grant {width} {engine} {len(tests)}/{len(tests)} full traces and {len(live)} live frames agree", flush=True)
    return ir, len(tests)


def sample(api, ir):
    # Sample a separate untimed run. Forward progress never depends on
    # catching an overlap in /proc. Verify the full repeated output too.
    jobs = [(i, f"p{i}", api.commands(*[f"row{j}" for j in range(96)])) for i in range(4)]
    record, reply = scripts.serial(api, jobs, api.plain("z"), 1, [("p", 1)] * 96)
    repetitions = 32
    data = ("T" + record[1:] + "\n").encode() * repetitions
    expected = (reply + ".\n").encode() * repetitions
    source = api.TMP / "repeat.in"
    sink = api.TMP / "repeat.out"
    source.write_bytes(data)
    for width in (1, 2, 4):
        binary = api.TMP / f"threads-{width}"
        api.execute([api.COMPILER, "build", ir, *api.LIB, "--grant", "input", "--grant", "out",
                     "--grant", f"threads={width}", "-o", binary])
        peak = tasks_peak = samples = above = 0
        deadline = time.monotonic() + 30
        with source.open("rb") as inp, sink.open("wb") as out:
            with subprocess.Popen([binary], stdin=inp, stdout=out) as child:
                proc = Path(f"/proc/{child.pid}")
                try:
                    while child.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(binary)
                        try:
                            tasks_peak = max(tasks_peak, len(list((proc / "task").iterdir())))
                            status = (proc / "status").read_text()
                            current = int(status.split("Threads:")[1].split()[0])
                            peak = max(peak, current)
                            above += current > width
                            samples += 1
                        except (FileNotFoundError, ProcessLookupError):
                            break
                    assert child.wait(timeout=1) == 0
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait()
        api.compare(f"sample {width}", sink.read_bytes(), expected)
        # The grant controls paired computation. /proc also observes
        # kernel task lifetime. Record excursions, including the width-one
        # control, without treating a sampler as a concurrency proof.
        assert samples and peak >= 1 and tasks_peak >= 1
        if width == 1:
            assert peak == tasks_peak == 1
        print(f"native grant {width}, 4 slots, {samples} samples, Threads peak {peak}, "
              f"task list peak {tasks_peak}, {above} Threads samples over grant")


def verify(api, engine):
    ir, count = replay(api, engine)
    if engine == "native":
        sample(api, ir)
    print(f"complete {engine} {count} serial and {count * 3} scoped replays")


if __name__ == "__main__":
    import check
    check.TMP.mkdir(parents=True, exist_ok=True)
    verify(check, sys.argv[1])
