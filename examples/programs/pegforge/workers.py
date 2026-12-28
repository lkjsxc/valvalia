"""Check the ordered batch and sample Linux tasks on a native launch."""
import os
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent

# The repeated grammar includes a failed alternative, so both workers
# should see a cached child, including on the shorter successful fallback.
BATCH = [("x" + "(" * 12 + str(i) + "+1" + ")" * 12 if i % 2 == 0
          else f'k{{id:{i},words:["left","right"]}}') for i in range(32)]
NAMED = ["rA=Bx|By;B=abc|ab:ab" + ("y" if i % 2 else "!") for i in range(32)]


# Each worker gets the same mix and the same compiled named grammar.
INPUTS = BATCH[:16] + NAMED[:16] + BATCH[16:] + NAMED[16:]


def compare(want, got):
    for i, (expected, result) in enumerate(zip(want, got, strict=True)):
        if expected != result:
            raise SystemExit(f"worker record {i} expected {expected!r}, got {result!r}")


def native(compiler, work, expected):
    image = work / "two_workers"
    subprocess.run([compiler, "build", HERE / "main.vva", "--grant", "args",
                    "--grant", "out", "--grant", "threads=2", "-o", image],
                   check=True, timeout=40)
    with (work / "threaded.out").open("wb") as stream:
        peak = 0
        for _ in range(5):
            stream.seek(0)
            stream.truncate()
            with subprocess.Popen([image, *INPUTS], stdout=stream) as proc:
                deadline = time.monotonic() + 10
                try:
                    while proc.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("worker deadline")
                        try:
                            tasks = os.listdir(f"/proc/{proc.pid}/task")
                        except FileNotFoundError:
                            break
                        peak = max(peak, len(tasks))
                    if proc.wait(timeout=5):
                        raise SystemExit("native worker failed")
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            compare(expected, (work / "threaded.out").read_text().splitlines())
            if peak >= 2:
                break
        if peak < 2:
            raise SystemExit("no second native Linux task observed")
    print(f"native worker image peak {peak} Linux tasks, ordered output PASS", flush=True)


def run(compiler, engine, oracle, work):
    inputs = INPUTS
    expected = subprocess.check_output([oracle, *inputs], text=True, timeout=10).splitlines()
    results = subprocess.check_output(
        [compiler, "run", HERE / "main.vva", "--engine", engine,
         "--grant", "args", "--grant", "out", "--grant", "threads=2", "--", *inputs],
        timeout=50, text=True).splitlines()
    compare(expected, results)
    print(f"{engine} width 2 PASS {len(BATCH)} alternating + {len(NAMED)} shared grammar", flush=True)
    if engine == "native":
        native(compiler, work, expected)
