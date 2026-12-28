"""Exercise the trace consumer on the engine's own output and malformed input."""
import os
import sys
from check import HERE, WORK, run
from replay import frames

def dumps(log):
    result = bytearray()
    for _, canvas, full in frames(log):
        canvas[:] = full
        result += ("G " + " ".join(map(str, full)) + "\n").encode()
    return bytes(result)

def check(engine):
    WORK.mkdir(parents=True, exist_ok=True)
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE/"main.vva",
           "--engine", engine, "--grant", "input", "--grant", "out"]
    replay = cmd + ["--entry", "replay"]
    cases = [(HERE/f"fixtures/{name}.log").read_bytes() for name in ("runs","retry","style")]
    trace = run(cmd, b"".join(cases))
    lines = iter(trace.splitlines(True))
    stream = bytearray()
    for case in cases:
        stream += case.splitlines(True)[0]
        for line in lines:
            stream += line
            if line.startswith(b"G "):
                break
    assert next(lines, None) is None
    actual = run(replay, stream)
    expected = b"".join(map(dumps, cases))
    assert actual == expected and expected.count(b"G ") == 11
    print(engine, "expanded 11 frames")
    word = b"72339069014638657"
    broken = b"10 3 1\nF\nR 0 0 1 " + word + b"\nR 0 1 2 " + word + b"\n.\n"
    assert run(replay, broken) == b"ERROR 4 5 overlapping or adjacent runs\n"
    print(engine, "rejected adjacent runs")

if __name__ == "__main__":
    check(sys.argv[1])
