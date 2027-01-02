"""Linux-only. Inspect checked IR and sample the compiled program itself."""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from check import HERE, TARGET
from oracle import MAP, streaming


def observe(binary, count):
    points = [(i, -2 if i % 2 else 10, i % 3) for i in range(16)]
    src, expected = streaming(MAP, [points[:8], points[8:]], "pair")
    samples = Counter()
    with (tempfile.TemporaryFile(dir=TARGET) as data,
          tempfile.TemporaryFile(dir=TARGET) as actual):
        data.write((src + "\n").encode() * count)
        data.seek(0)
        deadline = time.monotonic() + 40
        with subprocess.Popen([binary], stdin=data, stdout=actual) as process:
            try:
                task = Path(f"/proc/{process.pid}/task")
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native repetitions")
                    try:
                        n = len(os.listdir(task))
                    except FileNotFoundError:
                        break
                    if n:
                        samples[n] += 1
                    time.sleep(0.0005)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
            assert process.returncode == 0
        actual.seek(0)
        assert actual.read() == (expected + "\n").encode() * count
    assert samples
    return samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=256)
    args = parser.parse_args()
    assert args.repeat > 0
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    common = [str(HERE / "main.vva"), "--no-store", "--library-dir",
              str(compiler.parent / "library"), "--entry", "threaded"]
    TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        ir = Path(tmp) / "pair.vvair"
        subprocess.run([compiler, "ir", *common, "-o", ir], timeout=90, check=True)
        text = ir.read_text()
        sites = re.findall(r"^@\S+ par$", text, flags=re.MULTILINE)
        assert text.startswith("valvalia-ir 1\n") and sites
        print("paired calls", sites, flush=True)
        for grant in (1, 2, 4):
            exe = Path(tmp) / f"run{grant}"
            subprocess.run([compiler, "build", *common, "--grant", "input",
                            "--grant", "out", "--grant", f"threads={grant}", "-o", exe],
                           timeout=90, check=True)
            seen = observe(exe, args.repeat)
            print(f"threads={grant} slots=2 peak={max(seen)} samples={dict(seen)} "
                  f"expected={args.repeat} completed={args.repeat} matched={args.repeat} "
                  "missing=0 complete", flush=True)


if __name__ == "__main__":
    main()
