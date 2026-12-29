"""Check the call targets in the emitted program and run that same IR."""
from pathlib import Path
import re
import shutil
import subprocess
import time

from oracle import OLD, NEW, FAILED, batched, paired

HERE = Path(__file__).resolve().parent
WIDTHS = (1, 2, 4)


def scenarios():
    yield (HERE / "fixtures/example/scripts").read_text(), (
        "old action top 1 2 4 exact\nnew action go 1 1 3 timeout\n"
        "new action go 2 2 7 timeout\nfirst 1\ntiming 1 4 3\ntiming 2 4 7\n")
    yield (HERE / "fixtures/advance").read_text(), (HERE / "fixtures/advance.out").read_text()
    yield ("show trace\nmap m 2\nbind go g | t\nmap n 3\nbind next t g\n"
           "key 0 t\nkey 1 g\nend 5"), (
        "m action go 1 1 0 exact\nm action go 2 2 1 exact\nn action next 1 2 1 exact\n")
    yield paired([], 0)
    yield paired([(0, "g"), (1, "x"), (2, "g")], 4)
    # Key 65 makes a b c impossible. Replaying b d crosses the packet
    # boundary. A second difference must not replace the first.
    keys = [(t, "z") for t in range(62)]
    keys.extend([(62, "a"), (63, "b"), (64, "d"), (65, "a")])
    yield paired(keys, 72, FAILED)
    yield batched([*keys[:64], "pass", *keys[64:], "pass", 69, 70], 72, FAILED)
    # Stop immediately before expiry. Try both an arrival and an advance
    # exactly at the deadline, then a new match with the previous timer stale.
    for release in [[(2, "g")], [2, (2, "g")]]:
        yield batched([(0, "g"), "pass", 1, *release, "pass", (3, "g"), 4], 6)
    yield batched([(0, "a"), "pass", (1, "b"), "pass", (3, "d"), "pass",
                   (4, "a"), 8, 9, 11], 12, FAILED)
    yield batched([(0, "g"), "pass", 2, "pass"], 3,
                  (OLD, ("new", 3, OLD[2])))
    yield batched([(0, "g"), (0, "x"), "pass", (1, "g"), "pass",
                   (2, "x"), "pass", 4], 8, (NEW, OLD), audit=True)
    # One genuine saved message for the restarted script, with the same
    # map and pass numbers, both maps still waiting on the cancelling pass.
    pending = [(0, "a"), (1, "b"), "pass"]
    yield batched(pending, None, FAILED, audit=True)
    yield batched([*pending, (2, "d"), "pass", (3, "a"), 8, 10], 11,
                  FAILED, audit=True, stale=True)


def ir_calls(path):
    text = path.read_text()
    assert text.startswith("valvalia-ir 1\n")
    functions = re.findall(r'^fn "([^"]+)" (.*?)^endfn$', text, re.M | re.S)
    names = [name for name, _ in functions]

    def calls(index):
        return [int(n) for n in re.findall(r"^@\S+ call \d+ (\d+)", functions[index][1], re.M)]

    for entry in ("paired", "reversed"):
        chain = [entry, "serve", "evaluate", "session::play", "execution::dispatch",
                 "execution::pair"]
        for parent, child in zip(chain, chain[1:]):
            assert names.index(child) in calls(names.index(parent)), (parent, child)

    spawn, join = calls(names.index("execution::pair"))
    assert names[spawn].startswith("$std::task::spawn<")
    assert names[join].startswith("$std::task::join$")
    markers = re.findall(r"^(@\S+) par\n@\S+ call \d+ (\d+) .*\n@\S+ call \d+ (\d+) ",
                         functions[spawn][1], re.M)
    [(site, local, worker)] = markers
    arms = [int(local), int(worker)]
    assert arms[0] != arms[1]
    for arm in arms:
        assert names[arm].startswith("$std::task::run<")
        [closure] = calls(arm)
        assert names[closure].startswith("$closure:")
        assert calls(closure) == [names.index("batch::process")]
    print("IR", "spawn", spawn, site, "par", *arms, "batch::process",
          names.index("batch::process"), "join", join, flush=True)


def sample(root, compile_cmd, run):
    # Poll a fresh native executable while it processes many independent
    # scripts. A file for stdout avoids blocking the child on a full pipe.
    keys = [(i, "gxxg"[i % 4]) for i in range(129)]
    script, answer = paired(keys, 135)
    repeats = 192
    (root / "scripts").write_text("\n.\n".join([script] * repeats))
    expected = (answer + ".\n") * repeats
    assert len(expected) <= 4194304
    peaks = []
    for width in WIDTHS:
        program = root / f"sample-{width}"
        run([*compile_cmd, "--grant", f"threads={width}", "-o", program])
        output = root / "sample.out"
        peak = observations = 0
        with output.open("wb") as stream, subprocess.Popen([program], stdout=stream) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            limit = time.monotonic() + 30
            try:
                while child.poll() is None:
                    if time.monotonic() >= limit:
                        raise TimeoutError(program)
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                        observations += 1
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0001)
            finally:
                if child.poll() is None:
                    try:
                        child.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
        assert child.returncode == 0 and observations > 0 and peak > 0
        assert output.read_text() == expected
        peaks.append(f"grant={width} peak={peak} samples={observations}")
    print("Linux tasks including owner", *peaks, "scripts per width", repeats)


def lost_cursor(root, compiler, common, engine, run):
    # Only the cursor is damaged. Both IDs, decision logs, next positions
    # and deadlines would be correct at the end of this first batch.
    scratch = root / "lost-cursor"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    replay = scratch / "replay.vva"
    original = replay.read_text()
    assert original.count("self.node = node;") == 1
    replay.write_text(original.replace("self.node = node;", "self.node = 0;"))
    shutil.copyfile(HERE / "fixtures/advance", scratch / "scripts")
    actual = run([compiler, "run", scratch / "main.vva", *common, "--engine", engine,
                  "--entry", "reversed", "--grant", f"source={scratch}", "--grant", "out",
                  "--grant", "threads=2"])
    assert actual == "error slot\n.\n", actual
    print("SLOTS", engine, "rejected lost cursor before publication")


def check_scoped(root, compiler, common, engine, rust, run, compare):
    data = [(s, answer.replace("@id", str(i)))
            for i, (s, answer) in enumerate(scenarios(), 1)]
    scripts = root / "scripts"
    scripts.write_text("\n.\n".join(s.rstrip("\n") for s, _ in data))
    expected = "".join(answer + ".\n" for _, answer in data)
    compare("Rust slots", data, expected, run([rust, scripts]))
    ir = root / "slots.vvair"
    run([compiler, "ir", HERE / "main.vva", *common, "--entry", "paired", "-o", ir])
    ir_calls(ir)
    program = [ir, *common, "--grant", f"source={root}", "--grant", "out"]
    command = [compiler, "run", *program, "--engine", engine]
    serial = run([*command, "--entry", "main"])
    compare("serial slots", data, expected, serial)
    for entry in ("paired", "reversed"):
        for width in WIDTHS:
            output = run([*command, "--entry", entry, "--grant", f"threads={width}"])
            compare((engine, entry, width), data, serial, output)
            print("SLOTS", engine, entry, width, len(data), "scripts", len(output), "bytes",
                  flush=True)
    lost_cursor(root, compiler, common, engine, run)
    if engine == "native":
        sample(root, [compiler, "build", *program, "--entry", "paired"], run)
