"""Check the scoped and slice paths on the same captures under explicit grants."""
from pathlib import Path
import subprocess
import time
import oracle

GRANTS = (1, 2, 4)
SLOTS = (1, 2, 3, 4)
REPEAT = 96
SITES = ("$std::task::spawn<", "$std::slice::visit_chunks<")


def expected(engine):
    repeated = REPEAT*len(SLOTS) if engine == "native" else 0
    return len(SITES) + len(GRANTS)*(len(list(oracle.teams())) + repeated)


def paired(ir):
    current = ""
    found = {}
    for row in ir.read_text().splitlines():
        if row.startswith('fn "'):
            current = row.split('"')[1]
        if row.startswith("@") and row.endswith(" par"):
            for name in SITES:
                if current.startswith(name):
                    found[name] = row
    for name in SITES:
        print(f"paired {name[:-1]} {found[name]}", flush=True)
    return len(found)


def sample(exe, tmp, raw, want, compare):
    # Use files so neither pipe backpressure nor a blocked writer prevents
    # sampling. Only observe the child running the freshly built program.
    source, result = tmp/"repeat.txt", tmp/"repeat.out"
    source.write_bytes(raw)
    (tmp/"repeat.expected").write_bytes(want)
    peak = samples = 0
    with source.open("rb") as src, result.open("wb") as dst:
        with subprocess.Popen([exe], stdin=src, stdout=dst) as p:
            status = Path(f"/proc/{p.pid}/status")
            deadline = time.monotonic() + 45
            try:
                while p.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native team sample")
                    try:
                        with status.open() as lines:
                            for line in lines:
                                if line.startswith("Threads:"):
                                    peak = max(peak, int(line.split()[1]))
                                    samples += 1
                                    break
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0005)
                if p.wait(timeout=1):
                    raise RuntimeError(f"native sample exit {p.returncode}")
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
    compare("repeated team", result.read_bytes(), want)
    assert samples > 0 and peak >= 1
    return samples, peak


def exercise(engine, run, compare, number, compiler, flags, grants, here, tmp):
    ir = tmp/"team.vvair"
    run([compiler, "ir", here/"main.vva", *flags, "-o", ir])
    done = paired(ir)
    cases = [(source, answer.removeprefix("@1\n")) for source,answer in oracle.teams()]
    raw = "".join(line for line,_ in cases).encode()
    want = number(body for _,body in cases).encode()
    (tmp/"team.txt").write_bytes(raw)
    (tmp/"team.expected").write_bytes(want)
    compare("Rust scoped", run([tmp/"rust"], raw), want)
    for grant in GRANTS:
        rights = [*grants, "--grant", f"threads={grant}"]
        command = [compiler, "run", ir, *flags, "--engine", engine, *rights]
        compare(f"{engine} grant {grant}", run(command, raw), want)
        done += len(cases)
        print(f"{engine} grant={grant} matched={len(cases)} slots=serial,1,2,3,4", flush=True)
        if engine == "native":
            exe = tmp/f"scope-{grant}"
            run([compiler, "build", ir, *flags, *rights, "-o", exe])
            for slots in SLOTS:
                line,answer = next((s,a) for s,a in cases if s.startswith(f"team/{slots}/forward/"))
                samples, peak = sample(exe, tmp, line.encode()*REPEAT,
                                       number([answer]*REPEAT).encode(), compare)
                print(f"native grant={grant} slots={slots} repeats={REPEAT} "
                      f"samples={samples} observed_peak={peak}", flush=True)
                done += REPEAT
    return done
