"""Check paired calls in the emitted IR and sample Linux task directories."""
import argparse
from pathlib import Path
import re
import subprocess
import time
from check import COSTS, HERE, WORK, command, line, run, session


def paired():
    path = WORK / "kana.vvair"
    run(command("ir", HERE / "main.vva", "-o", path))
    contents = path.read_text()
    assert contents.startswith("valvalia-ir 1\n")
    functions = contents.split('\nfn "')[1:]
    names = [f.split('"', 1)[0] for f in functions]

    def calls(i):
        return [int(x) for x in re.findall(r"^@\d+:\d+ call \d+ (\d+)", functions[i], re.M)]

    def parallel(i):
        match = re.search(r"^@\d+:\d+ par\n(@\d+:\d+ call .*\n){2}", functions[i], re.M)
        assert match, names[i]
        return [int(row.split()[3]) for row in match.group().splitlines()[1:]]

    pair = names.index("dispatch::pair")
    spawn, join = [i for i in calls(pair) if names[i].startswith("$std::task::")]
    assert names[spawn].startswith("$std::task::spawn<")
    assert names[join].startswith("$std::task::join$")
    branches = parallel(spawn)
    assert len(set(branches)) == 2
    for branch in branches:
        closure, = calls(branch)
        assert names[branch].startswith("$std::task::run<")
        assert names[closure].startswith("$closure:")
        assert calls(closure) == [names.index("batch::search")]
    chunks, = [i for i, name in enumerate(names) if name.startswith("$std::slice::visit_chunks<")]
    assert parallel(chunks) == [chunks, chunks]
    print(f"IR dispatch::pair {pair} spawn {spawn} branches {branches} "
          f"both call batch::search via closures, join {join}, slice recursion {chunks}")


def sample(binary, grant, slots):
    book = [("かみを", str(i), i % 2, i) for i in range(24)]
    ops = ["+", "か", "+", "み", "+", "を", "!", 1, 3, "~"]
    data = line("T", book, COSTS, slots, 1, *ops) + b"\n"
    reply = session(book, ops, width=slots).encode() + b".\n"
    repeats = 256
    source = WORK / "repeat.tsv"
    sink = WORK / "repeat.txt"
    source.write_bytes(data * repeats)
    counts = []
    with source.open("rb") as inp, sink.open("wb") as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as p:
            tasks = Path(f"/proc/{p.pid}/task")
            deadline = time.monotonic() + 10
            try:
                while p.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("sample")
                    try:
                        counts.append(len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0003)
                assert p.wait(timeout=1) == 0
            finally:
                if p.poll() is None:
                    p.kill()
    assert counts and max(counts) > 0 and sink.read_bytes() == reply * repeats
    print(f"native grant={grant} slots={slots} observed={sorted(set(counts))} "
          f"samples={len(counts)} exact={repeats}/{repeats}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("grant", type=int, choices=(1, 2, 4))
    grant = parser.parse_args().grant
    paired()
    binary = WORK / "kana"
    run(command("build", HERE / "main.vva", "--grant", "input", "--grant", "out",
                "--grant", f"threads={grant}", "-o", binary))
    for width in range(1, 5):
        sample(binary, grant, width)
    print("expected 4 completed 4 missing 0 complete")
