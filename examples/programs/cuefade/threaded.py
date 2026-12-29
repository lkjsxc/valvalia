"""Exercise the window protocol, paired IR and native executable."""
from pathlib import Path
import re
import subprocess
import time

from oracle import expected, revised

HERE = Path(__file__).resolve().parent
WIDTHS = (1, 2, 4)
SAMPLE_SLOTS = (2, 4)
COPIES = 32


def variant(source, cut, slots, reverse=1, retry=0):
    header, body = source.split("\n", 1)
    _, width, end, *_ = header.split()
    return f"parallel {width} {end} {cut} {slots} {reverse} {retry}\n{body}"


def plain(source):
    if "\nreplace " in source:
        source, _, _ = revised(source)
    head, body = source.split("\n", 1)
    return "trace " + " ".join(head.split()[1:3]) + "\n" + body


def scripts():
    restart = (HERE / "fixtures/restart.txt").read_text()
    late = (HERE / "fixtures/late.txt").read_text()
    groups = (HERE / "fixtures/groups.txt").read_text()
    for src in (restart, late):
        yield src
        yield variant(src, 1, 2)
        yield variant(src, 3, 2, 0)
        yield variant(src, 4, 2, 1, 1)
        yield variant(src, 64, 4, 1, 1)
    for cut, slots in [(1, 1), (1, 2), (2, 4), (3, 3), (7, 2), (16, 4)]:
        yield variant(groups, cut, slots)
    for change in ("front path 1 0", "back spare 2 255", "front return 1 60",
                   "front return 1 1 1 2", "back path 1 5"):
        yield restart + "replace " + change
    # A long pause with empty completions and a new claim on the last tick.
    yield ("parallel 1 5 1 2 1 1\ntrack a 0\ntrack b 0\ncue b red 1 99\n"
           "go 0 red\nrelease 4 b 1\ngo 5 red\ninspect 5 1")
    yield "parallel 1 0 8 2 0 1\ntrack a 0\ncue a idle 1 0\ninspect 0 1"


def cases():
    seen = set()
    for source in scripts():
        answer = expected(source)
        for name in ("restart", "late"):
            root = HERE / "fixtures" / name
            if source == root.with_suffix(".txt").read_text():
                if answer != root.with_suffix(".out").read_text():
                    raise ValueError(f"wrong {name} fixture")
        yield source.replace("parallel", "block", 1), answer
        yield source, answer
        # Compare also with the uninterrupted, edited-from-start show.
        clean = plain(source)
        if clean not in seen:
            seen.add(clean)
            yield clean, expected(clean)
    head = "parallel 1 0 1 2 1 0\ntrack desk 0\ncue desk red 1 20\n"
    for bad, reason in [
        (head.replace("1 2 1 0", "1 0 1 0"), "1 5 slots"),
        (head.replace("1 2 1 0", "1 1 1 1"), "1 5 retry"),
        (head + "go 0 unknown", "4 3 cue"),
        (head + "manual 0 1 256", "4 4 level"),
        (head + "replace desk red 1 0\ngo 0 red", "5 1 section"),
    ]:
        for mode in ("block", "parallel"):
            yield bad.replace("parallel", mode, 1), f"error {reason}\n"


def crosscheck(pairs, chunks):
    replies = dict(zip((src for src, _ in pairs), chunks))
    count = 0
    for src, reply in replies.items():
        if not src.startswith("parallel "):
            continue
        if replies[src.replace("parallel", "block", 1)] != reply:
            raise ValueError(f"threaded and serial delivery differ\n{src}")
        if not reply.startswith("error"):
            actual = "".join(line for line in reply.splitlines(True)
                             if line.startswith(("F ", "C ", "I ")))
            if replies[plain(src)] != actual:
                raise ValueError(f"uninterrupted playback differs\n{src}")
        count += 1
    if not count:
        raise ValueError("no threaded comparisons")
    return count


def verify_ir(path):
    text = path.read_text()
    if not text.startswith("valvalia-ir 1\n"):
        raise ValueError("wrong IR version")
    functions = re.findall(r'^fn "([^"]+)"[^\n]*\n(.*?)^endfn$', text, re.M | re.S)

    def locate(prefix):
        [index] = [i for i, (name, _) in enumerate(functions) if name.startswith(prefix)]
        return index

    def calls(i):
        return list(map(int, re.findall(r"^@\S+ call \d+ (\d+)", functions[i][1], re.M)))

    two = locate("dispatch::two")
    update = locate("$std::task::update<")
    spawn = locate("$std::task::spawn<")
    join = locate("$std::task::join$")
    chunks = locate("$std::slice::visit_chunks<")
    if calls(two).count(update) != 1 or calls(update).count(spawn) != 1 or calls(update).count(join) != 1:
        raise ValueError("missing update, spawn or join in IR")
    for site in (spawn, chunks):
        body = functions[site][1]
        if not re.search(r"^@\S+ par\n@\S+ call [^\n]+\n@\S+ call ", body, re.M):
            raise ValueError(f"missing paired calls in {functions[site][0]}")
    print(f"IR paired calls task={spawn} slice={chunks} update={update} join={join}")


def sample(binary, tmp, width, slots):
    source = variant((HERE / "fixtures/groups.txt").read_text(), 1, slots)
    data = tmp / "sample.txt"
    result = tmp / "sample.out"
    data.write_text("%\n".join([source] * COPIES))
    want = (expected(source) + ".\n").encode() * COPIES
    peak = samples = 0
    with data.open("rb") as inp, result.open("wb") as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as process:
            tasks = Path(f"/proc/{process.pid}/task")
            deadline = time.monotonic() + 30
            try:
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("native sample")
                    try:
                        n = len(list(tasks.iterdir()))
                    except FileNotFoundError:
                        break
                    if n:
                        samples += 1
                        peak = max(n, peak)
                    time.sleep(0.0001)
                process.wait(timeout=2)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    if process.returncode or result.read_bytes() != want or not samples:
        raise ValueError(f"native sample failed width={width} slots={slots} samples={samples}")
    print(f"native grant={width} slots={slots} peak={peak} samples={samples} checked={COPIES}")
