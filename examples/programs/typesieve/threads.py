"""Check module order on both engines and observe native worker creation."""
import json
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent


def observed_run(exe, mode, body, tmp):
    # Files keep the child from waiting for a pipe reader during sampling.
    source = tmp / "request"
    source.write_text(mode + "\n" + body)
    result = tmp / "answer"
    peak = 0
    with source.open("rb") as stdin, result.open("wb") as stdout:
        with subprocess.Popen([exe], stdin=stdin, stdout=stdout) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 30
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(mode)
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    time.sleep(0.001)
                if child.wait(timeout=2) != 0:
                    raise RuntimeError(mode)
            finally:
                if child.poll() is None:
                    child.kill()
    return result.read_bytes(), peak


def observe(compiler, tmp):
    exe = tmp / "modules"
    subprocess.run([compiler, "build", HERE / "main.vva", "--no-store",
                    "--grant", "input", "--grant", "out", "--grant", "threads=2",
                    "-o", exe], check=True, timeout=60)
    # Give both arms enough work to overlap for more than a sampling period.
    # The two modules reuse the same names with different concrete types.
    n = 6000
    left = "(" + ",".join(["let x = 1 in x"] * n) + ")"
    right = "(" + ",".join(["let x = true in x"] * n) + ")"
    body = left + "\n%%\n" + right
    reference, peak = observed_run(exe, "modules-serial", body, tmp)
    if peak != 1 or reference.count(b"x : Int\n") != n or reference.count(b"x : Bool\n") != n:
        raise AssertionError(("serial module count", peak, reference[:100]))
    for mode in ("modules", "modules-reverse"):
        output, peak = observed_run(exe, mode, body, tmp)
        if output != reference or peak != 2:
            raise AssertionError((mode, peak, output[:100]))
        print(f"{mode} native peak {peak} threads, {2*n} bindings", flush=True)
    print("complete 2/2 native submission orders observed")


def verify(engine, compiler, program, rust, compare, tmp):
    pairs = json.loads((HERE / "modules.json").read_text())
    count = 0
    for left, right, expected in pairs:
        body = left + "\n%%\n" + right
        compare(rust, "modules-serial\n" + body, expected, "rust modules")
        for mode in ("modules-serial", "modules", "modules-reverse"):
            width = "1" if mode == "modules-serial" else "2"
            compare([*program, "--grant", "threads=" + width],
                    mode + "\n" + body, expected, engine + " " + mode)
            count += 1
    if engine == "native":
        observe(compiler, tmp)
    assert len(pairs) >= 2 and count == 3 * len(pairs)
    print(f"complete {engine} {count}/{3*len(pairs)} module comparisons")
