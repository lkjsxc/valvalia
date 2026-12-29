"""Exercise serial and joined pricing with both physical lane assignments."""
from pathlib import Path
import re
import subprocess
import time

from mutant import distinguish, scratch
from oracle import expected
from workload import workload


def sample(binary, script, want, width, temp, compare):
    # Sample the actual ELF with input and output files so neither pipe can
    # block. No sampled run contributes to the speed comparison.
    source = temp / "repeat.txt"
    result = temp / "repeat.out"
    source.write_text(script)
    peak = samples = 0
    with source.open() as inp, result.open("w") as out:
        with subprocess.Popen([binary], stdin=inp, stdout=out) as process:
            tasks = Path(f"/proc/{process.pid}/task")
            start = time.monotonic()
            while process.poll() is None:
                if time.monotonic() - start > 25:
                    process.kill()
                    raise TimeoutError("native sampling")
                try:
                    peak = max(peak, len(list(tasks.iterdir())))
                    samples += 1
                except FileNotFoundError:
                    break
                time.sleep(0.0001)
            process.wait(timeout=2)
            assert process.returncode == 0
    compare("sampled ELF", want, result.read_text())
    assert 1 <= peak <= width
    print(f"native grant {width}, observed peak {peak} tasks in {samples} samples", flush=True)


def exercise(here, compiler, flags, grants, engine, temp, script, want, rust, execute, compare):
    ir = temp / "joined.vvair"
    execute([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    text = ir.read_text()
    pairs = re.findall(r"^@[^ ]+ par$", text, re.MULTILINE)
    assert text.startswith("valvalia-ir 1") and pairs and "std::slice::par_for_each" in text
    print(f"paired IR {pairs}", flush=True)
    challenge = (here / "fixtures/13.txt").read_text()
    witness = expected(challenge)
    for layout in ("serial", "parallel", "reverse"):
        compare(f"Rust {layout}", want, execute([rust], f"workers {layout}\n" + script))
    if engine == "native":
        repeated = workload("contested", "fresh", batches=120)
        baseline = expected(repeated)
    for width in (1, 2, 4):
        access = [*grants, "--grant", f"threads={width}"]
        cmd = [compiler, "run", ir, *flags, "--engine", engine, *access]
        layouts = ["parallel", "reverse"]
        if width == 1:
            layouts.insert(0, "serial")
        for layout in layouts:
            got = execute(cmd, f"workers {layout}\n" + script)
            compare(f"{engine} width {width} {layout}", want, got)
            print(f"PASS {engine} grant {width} {layout} {len(got.splitlines())} rows",
                  flush=True)
        if engine == "native":
            binary = temp / f"till{width}"
            execute([compiler, "build", ir, *flags, *access, "-o", binary])
            sample(binary, repeated, baseline, width, temp, compare)
    compare(engine + " correct retry", witness, execute(cmd, challenge))
    wrong = [compiler, "run", scratch(here, temp), *flags, "--engine", engine, *access]
    distinguish(compare, engine, witness, execute(wrong, challenge))
