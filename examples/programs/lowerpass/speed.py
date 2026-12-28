"""Time a dependency chain whose live set fits the physical registers."""
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def generate(size):
    assert size >= 2
    return ("fn 13 -7\nblock 0\nin 0 0\nin 1 1\n"
            + "add 0 0 1\n" * (size - 2) + "ret 0 1\nend\n")


def measure(engine, size, oracle=None):
    data = generate(size)
    command = ([oracle, "speed"] if engine == "rust" else
               [os.environ["VALVALIA_COMPILER"], "run", str(HERE / "speed.vva"),
                "--engine", engine, "--grant", "input", "--grant", "out", "--grant", "clock"])
    output = subprocess.run(command, input=data, text=True, stdout=subprocess.PIPE,
                            timeout=600, check=True).stdout.splitlines()
    expected = f"output {13 - 7 * (size - 2)} -7"
    assert output[-1] == expected, output[-1]
    print(engine, size, "ns", *output, flush=True)
    return dict((name, int(value)) for name, value in (row.split() for row in output[:-1]))


if __name__ == "__main__":
    measure(sys.argv[1], int(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else None)
