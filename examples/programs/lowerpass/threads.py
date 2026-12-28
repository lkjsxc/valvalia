"""Compare two work submission orders with the sequential dump, byte for byte."""
from pathlib import Path
import subprocess
import time


def parallel(command, specimens, actual, run, compare):
    # Build a single batch of functions with different graph shapes and costs.
    selected = {"pair", "identity", "irreducible", "rotate", "swap", "wide"}
    programs = []
    results = []
    for (name, program), result in zip(specimens, actual.split("%\n")):
        if name in selected:
            programs.append(program)
            results.append(result)
    assert len(programs) == len(selected)
    body = "\n".join(programs)
    expected = "".join(results) + "%\n"
    for order in ["13", "13 reverse"]:
        observed = run(command + ["--grant", "threads=2"], order + "\n" + body)
        compare(order, expected, observed)
    print(f"parallel {body.count('fn ')} functions, both orders match sequential output")


def observe(compiler, main, tmp, run):
    # An external Linux observation, independent of the program's own output.
    binary = str(tmp / "worker")
    run([compiler, "build", str(main), "--grant", "input", "--grant", "out",
         "--grant", "threads=2", "-o", binary])
    fixture = (main.parent / "fixtures" / "swap.lp").read_text()
    request = tmp / "batch"
    request.write_text("13\n" + fixture * 256)
    output = tmp / "output"
    with request.open() as source, output.open("wb") as sink:
        with subprocess.Popen([binary], stdin=source, stdout=sink) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 15
            peak = 0
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    child.kill()
                    raise TimeoutError("native thread observation")
                try:
                    peak = max(peak, len(list(tasks.iterdir())))
                except FileNotFoundError:
                    break
                time.sleep(0.0002)
            assert child.wait(timeout=2) == 0
    assert output.read_text().count("output 13 7\n") == 256
    assert peak == 2, f"observed {peak} native tasks"
    print("native observation complete 256/256 swaps, peak 2 threads")
