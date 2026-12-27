"""Compare Block Fork with deep copies and independent block identities."""

import argparse
from copy import deepcopy
from difflib import unified_diff
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
MAIN = HERE / "main.vva"
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")


def oracle(trace):
    data = bytearray(16)
    ids = list(range(4))
    next_id = 4
    saved = None
    rows = []
    for line in trace.splitlines():
        if line == "save":
            saved = deepcopy((data, ids))
        elif line == "restore":
            data, ids = deepcopy(saved)
        else:
            command, offset, value = line.split()
            if command != "write":
                raise ValueError(line)
            pos = int(offset)
            data[pos] = int(value)
            block = pos // 4
            if saved and ids[block] == saved[1][block]:
                ids[block] = next_id
                next_id += 1
        other = saved[0].hex() if saved else "-"
        mask = sum(1 << i for i in range(4) if saved and ids[i] == saved[1][i])
        rows.append(f"{data.hex()} {other} {mask}\n")
    return "".join(rows)


def run(engine, path, trace):
    return subprocess.run(
        [COMPILER, "run", path, "--engine", engine, "--grant", "input", "--grant", "out"],
        input=trace, text=True, stdout=subprocess.PIPE, check=True,
    ).stdout


def compare(name, expected, actual):
    if expected != actual:
        diff = unified_diff(expected.splitlines(True), actual.splitlines(True),
                            "oracle", name)
        raise ValueError("".join(diff))


def controls(engine, tmp, demo):
    source = MAIN.read_text()
    scratch = tmp / "main.vva"
    marker = "let index = block_index(offset);"
    if source.count(marker) != 1:
        raise ValueError("cannot locate the write")
    detach = "for block in &mut live { let _ = Rc::make_mut(block); }"
    scratch.write_text(source.replace(marker, marker + "\n                " + detach))
    expected = oracle(demo)
    actual = run(engine, scratch, demo)
    if expected.splitlines()[1].split()[-1] != "13" or actual == expected:
        raise ValueError("expected the demo to expose full detachment on row 2")
    compare("detach all", expected.replace(" 13\n", " 0\n", 1), actual)

    # Insert the unconditional call before any control flow in the real entry.
    head, sep, tail = source.partition("pub fn main(mut input: Stdin, mut out: Stdout) {")
    if not sep:
        raise ValueError("cannot locate main")
    for offset in (15, 16):
        call = f"\n    let last = block_index({offset}usize);\n    assert!(last == 3);"
        scratch.write_text(head + sep + call + tail)
        if offset == 15:
            compare("literal 15", expected, run(engine, scratch, demo))
        else:
            result = subprocess.run([COMPILER, "check", scratch], capture_output=True, text=True)
            line = head.count("\n") + 2
            reason = f":{line}:16: E_CONTRACT cannot prove precondition of `block_index`: arg0 < 16usize"
            if result.returncode <= 0 or reason not in result.stderr:
                raise ValueError(f"expected {reason}\n{result.stderr}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True, choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    demo = (HERE / "demo.txt").read_text()
    full = "".join(f"save\nwrite {i} {17*i}\nwrite {15-i} {i}\nrestore\n" for i in range(16))
    traces = {"demo": demo, "edges": (HERE / "edges.txt").read_text(), "64 commands": full}
    rows = 0
    for name, trace in traces.items():
        compare(name, oracle(trace), run(engine, MAIN, trace))
        rows += len(trace.splitlines())
    with TemporaryDirectory() as tmp:
        controls(engine, Path(tmp), demo)
    print(f"{engine} complete: 3/3 traces ({rows} rows), literal 15 passed, "
          "16 rejected with E_CONTRACT, detach-all rejected (mask 0 instead of 13)")


if __name__ == "__main__":
    main()
