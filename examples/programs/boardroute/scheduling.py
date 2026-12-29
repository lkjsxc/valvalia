"""Check paired calls and independently vary grants, slot counts and order."""
import re
import subprocess
import time
from pathlib import Path


def matrix():
    for width in (1, 2, 4):
        for order in ("forward", "reverse"):
            yield f"workers ../.. ../.. A:0:7,B:4:3 {width} {order} open:+1 -1 +6 +1,-1 -6"


def ir_pairs(ir):
    source = ir.read_text()
    assert source.startswith("valvalia-ir 1\n")
    functions = re.split(r'(?m)^fn "', source)
    pair = re.compile(r"(?m)^@\d+:\d+ par\n@\d+:\d+ call .*\n@\d+:\d+ call ")
    for name in ("$std::task::spawn<", "$std::slice::visit_chunks<"):
        matches = [f for f in functions if f.startswith(name) and pair.search(f)]
        if not matches:
            raise AssertionError(f"missing paired calls under {name}")
        print("checked IR", name, "bodies", len(matches))
    assert any(f.startswith("$std::task::update<") for f in functions)


def sample(program, work, grant, slots, line, answer):
    """File streams leave the observer free to sample live task directories."""
    count = 256
    data = ((line + "\n") * count).encode()
    expected = ((answer + "\n") * count).encode()
    assert len(data) <= 65536 and len(expected) <= 1048576
    infile = work / "repeated.in"
    outfile = work / "repeated.out"
    infile.write_bytes(data)
    peak = samples = 0
    with infile.open("rb") as inp, outfile.open("wb") as out:
        with subprocess.Popen([program], stdin=inp, stdout=out) as process:
            tasks = Path(f"/proc/{process.pid}/task")
            deadline = time.monotonic() + 45
            try:
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("thread sample")
                    try:
                        n = len(list(tasks.iterdir()))
                    except FileNotFoundError:
                        break
                    peak = max(peak, n)
                    samples += 1
                    time.sleep(0.0002)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait()
            assert process.returncode == 0
    assert samples and peak and outfile.read_bytes() == expected
    print(f"native grant={grant} slots={slots} peak={peak} samples={samples} repeats={count}")


def verify(engine, compiler, flags, grants, work, here, run, compare, lines, oracle):
    ir = work / "workers.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    ir_pairs(ir)
    rows = (here / "fixtures/13.txt").read_text().splitlines() + list(matrix())
    data = lines(rows)
    results = list(map(oracle.answer, rows))
    want = lines(results)
    (work / "workers.expected").write_bytes(want)
    (work / "workers.in").write_bytes(data)
    for grant in (1, 2, 4):
        permission = [*grants, "--grant", f"threads={grant}"]
        cmd = [compiler, "run", ir, *flags, "--engine", engine, *permission]
        compare(f"{engine} grant={grant}", data, run(cmd, data), want)
        print(engine, "grant", grant, "matched", len(rows), "worker requests")
        if engine == "native":
            program = work / f"sample-{grant}"
            run([compiler, "build", ir, *flags, *permission, "-o", program])
            for slots in (1, 2, 4):
                i = next(j for j, s in enumerate(rows) if f" {slots} forward open:" in s)
                sample(program, work, grant, slots, rows[i], results[i])
