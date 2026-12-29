"""Check scoped deliveries and sample the actual emitted executable."""
from pathlib import Path
import re
import shutil
import subprocess
import time
from oracle import batches

FIX = Path(__file__).resolve().parent / "fixtures"
WIDTHS = (1, 2, 4)


def commands(trace):
    queries = ["changes", "index 3", "break f 1", "break f 3 x 9"]
    for i in range(len(trace.splitlines())):
        queries.extend([f"seek {i}", "show 0", "show 1"])
    queries.extend(["seek 1", "watch 1 x", "find +", "find +", "find -",
                    "last 1 x", "continue +", "continue -", "step +", "step -",
                    "over +", "over -", "out +", "out -", "thread 1",
                    "find +", "step +", "step -", "show 0", "show 1"])
    return queries


def suite(mixed, recur, chunk):
    delivery = (FIX/"delivery.trace").read_text().replace("71 paired", "71")
    retry = (FIX/"retry.trace").read_text()
    balanced = (FIX/"balanced.trace").read_text()
    uneven = "symbols f x\n7 1 enter f\n4 1 enter f\n7 1 set x 11\n4 1 set x 7\n"
    for order in ["serial", "paired", "reverse"]:
        for raw, expected in [(delivery, mixed), (retry, mixed), (chunk(recur, 2), recur),
                              (chunk(balanced, 1), balanced), (chunk(uneven, 2), uneven)]:
            source = raw.replace("record 71\n", f"record 71 {order}\n")
            ops = commands(expected)
            if expected == uneven:
                ops += ["seek 4", "show 4", "show 7", "thread 7", "last 1 x"]
            if expected == recur:
                for i in range(1, 6):
                    for sign in ["+", "-"]:
                        ops += [f"seek {i}", f"find {sign}", f"seek {i}", f"continue {sign}"]
            yield batches(source, ops, expected)


def paired_ir(compiler, flags, entry, tmp, run):
    path = tmp/"stepback.vvair"
    run([compiler, "ir", entry, *flags, "-o", path])
    ir = path.read_text()
    bodies = re.split("^fn ", ir, flags=re.MULTILINE)
    spawn = [b for b in bodies if b.startswith('"$std::task::spawn<')]
    if not spawn or not any(re.search(r"^@[^ ]+ par$", b, re.MULTILINE) for b in spawn):
        raise ValueError("no paired call in task::spawn")
    print("IR paired call in std::task::spawn")
    return path


def corruption(compiler, flags, engine, tmp, run):
    for path in FIX.parent.glob("*.vva"):
        shutil.copy(path, tmp)
    program = tmp/"proposals.vva"
    shutil.copy(FIX/"proposals.vva", program)
    cmd = [compiler, "run", program, *flags, "--engine", engine,
           "--grant", "out", "--grant", "threads=2"]
    if run(cmd) != b"12 rejected, 12 accepted\n":
        raise ValueError("proposal rejection or retry")
    print("damaged proposals 12/12 rejected and retried")


def sample(compiler, flags, ir, width, case, tmp, run):
    binary = tmp/f"native{width}"
    run([compiler, "build", ir, *flags, "--grant", "input", "--grant", "out",
         "--grant", f"threads={width}", "-o", binary])
    _, source, answer = case
    count = 64
    data = tmp/"repeat.txt"
    data.write_text((source+"%%\n")*count)
    result = tmp/"output.txt"
    observed = []
    with data.open("rb") as src, result.open("wb") as dest:
        with subprocess.Popen([binary], stdin=src, stdout=dest) as proc:
            status = Path(f"/proc/{proc.pid}/status")
            deadline = time.monotonic()+45
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("thread sampling")
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith("Threads:"):
                                observed.append(int(line.split()[1]))
                                break
                    except (FileNotFoundError, ProcessLookupError):
                        proc.wait(timeout=1)
                        break
                    time.sleep(0.0002)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
    if proc.returncode or not observed or result.read_text() != (answer+".\n")*count:
        raise ValueError(f"sampling failed for width {width}")
    print(f"grant {width} slots 2 sampled maximum {max(observed)} samples {len(observed)} "
          f"repetitions {count}/{count}")
