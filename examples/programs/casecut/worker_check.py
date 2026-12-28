"""Independent worker assignment, join accounting and Linux sampling."""
from collections import Counter
from pathlib import Path
import re
import subprocess as sp
import tempfile
import time


def shutdown(trace, reverse, pipe):
    sizes = {}
    for row in trace.splitlines():
        if row.startswith("end "):
            # Each local dispatch shares exactly one case. A pipe
            # dispatch decodes the entire wave across all active cases.
            _, case, epoch, count = row.split()
            phase = epoch if pipe else (case,epoch)
            sizes[phase] = sizes.get(phase,0)+int(count)
    rows = []
    for worker in range(4):
        ordinal = 3-worker if reverse else worker
        loads = [len(range(ordinal,size,4)) for size in sizes.values()]
        reuse = sum(a == 0 < b for a,b in zip(loads,loads[1:]))
        rows.append(f"worker {worker} {len(loads)} {sum(loads)} {loads.count(0)} {reuse} {max(loads)}")
    rows.append(f"joined {len(sizes)} {sum(sizes.values())}")
    return "".join(row+"\n" for row in rows)


def check_ir(path):
    lines = path.read_text().splitlines()
    assert lines[0] == "valvalia-ir 1"
    functions = []
    pairs = []
    for i,line in enumerate(lines):
        if line.startswith("fn "):
            functions.append(line)
        if re.fullmatch(r"@\d+(?::\d+)? par",line):
            # The two calls must both recurse into this specialization.
            owner = len(functions)-1
            assert functions[owner].startswith('fn "$std::slice::visit_chunks<')
            for op in lines[i+1:i+3]:
                fields = op.split()
                assert fields[1] == "call" and int(fields[3]) == owner, op
            pairs.append((line,owner))
    assert len(set(owner for site,owner in pairs)) == 2, pairs
    print("paired calls",pairs,flush=True)


def observe(cmd, text, expected, width, folder):
    # Build from the exact same checked IR. Sample the program's own PID,
    # excluding the compiler and the sampling harness.
    exe = folder / f"workers-{width}"
    engine = cmd.index("--engine")
    build = [cmd[0],"build",*cmd[2:engine],*cmd[engine+2:],"-o",exe]
    sp.run(build,check=True,timeout=15)
    repeats = 128
    with tempfile.TemporaryFile(dir=folder) as source, tempfile.TemporaryFile(dir=folder) as sink:
        source.write(text.encode()*repeats)
        source.seek(0)
        p = sp.Popen([exe],stdin=source,stdout=sink)
        try:
            # A directory walk can count both a departing thread and
            # its successor. Sample the kernel's thread count directly.
            path = Path(f"/proc/{p.pid}/status")
            deadline = time.monotonic()+15
            samples = []
            while p.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError(exe)
                try:
                    status = path.read_bytes()
                    count = int(status.split(b"Threads:",1)[1].split()[0])
                except (FileNotFoundError, ProcessLookupError):
                    break
                if count:
                    samples.append(count)
                time.sleep(.0003)
            assert p.wait(timeout=2) == 0
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
        sink.seek(0)
        assert sink.read() == expected.encode()*repeats
    assert samples
    print(f"native width={width} repeats={repeats} samples={len(samples)} "
          f"histogram={sorted(Counter(samples).items())}",flush=True)
