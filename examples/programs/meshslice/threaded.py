"""Verify the paired calls, complete streams and sampled native process widths."""
from collections import Counter
from pathlib import Path
import re
import subprocess
from time import monotonic, sleep

from oracle import SLOPE
from shapes import obj, tube, box
from stream import GAP, LATE, ordered


def check_ir(path):
    text = path.read_text()
    assert text.startswith("valvalia-ir 1\n")
    functions = re.findall(r'^fn "([^"]+)".*?\n(.*?)^endfn', text, re.M | re.S)
    names = [name for name, _ in functions]

    # Function numbers in the call instruction index the emitted definitions.
    # Follow the worker entry to par_for_each and its paired recursive calls.
    def reachable(index):
        seen = set()
        stack = [index]
        while stack:
            i = stack.pop()
            if i not in seen:
                seen.add(i)
                stack.extend(map(int, re.findall(r"^@\d+:\d+ call \d+ (\d+)", functions[i][1], re.M)))
        return seen

    entry = names.index("worker::parallel_round")
    sites = []
    for routine in reachable(entry):
        if "slice::par_for_each" not in names[routine]:
            continue
        for i in reachable(routine):
            name, body = functions[i]
            if "slice::visit_chunks" not in name:
                continue
            calls = re.findall(r"^@\d+:\d+ par\n(@[^\n]+)\n(@[^\n]+)", body, re.M)
            for left, right in calls:
                assert left.split()[1] == right.split()[1] == "call"
                assert left.split()[3] == right.split()[3] == str(i)
                sites.append((name, left, right))
    assert sites, "missing par and its two direct calls"
    print("checked paired calls", sites, flush=True)


def cases():
    for shape, heights, budget in [
        (GAP,range(-1,9),1024), (LATE,range(8),8),
        (tube(),range(-1,4),1024), (SLOPE,range(-2,3),1024),
        (box(),range(2),1024),
    ]:
        for mode in ["serial","parallel","reverse"]:
            request = f"{mode} {heights.start} {len(heights)} {budget}\n"+obj(shape)
            yield request, "".join(ordered(shape,heights,mode,budget))


def sample(run, compiler, ir, flags, grants, width, tmp):
    binary = tmp / f"worker-{width}"
    run([compiler,"build",ir,*flags,*grants,"-o",binary])
    p,f = tube()
    shape = ([(x,y,z*16) for x,y,z in p],f)
    data = "parallel 0 32\n"+obj(shape)
    repeat = 12
    expected = ("".join(ordered(shape,range(32),"parallel"))+".\n")*repeat
    observations = Counter()
    src = tmp/"sampling.in"
    src.write_text("\n%%\n".join([data]*repeat))
    dst = tmp/"sampling.out"
    with src.open("rb") as stdin, dst.open("wb") as stdout:
        with subprocess.Popen([binary],stdin=stdin,stdout=stdout,stderr=subprocess.PIPE) as proc:
            status = Path("/proc")/str(proc.pid)/"status"
            deadline = monotonic()+60
            try:
                while proc.poll() is None:
                    if monotonic()>deadline:
                        raise TimeoutError("native thread sampling")
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith("Threads:"):
                                observations[int(line.split()[1])] += 1
                    except (ProcessLookupError,FileNotFoundError):
                        break
                    sleep(0.0005)
                _,err = proc.communicate(timeout=5)
                assert proc.returncode==0 and not err,err
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    assert observations and dst.read_text()==expected
    print(f"threads={width} 12x32 native /proc samples {dict(sorted(observations.items()))}",flush=True)


def check(run, compare, compiler, ir, flags, grants, engine, tmp, rust):
    check_ir(ir)
    inputs = list(cases())
    compare([rust],inputs)
    # Include a model failure on every schedule and grant, before any call to par.
    p,f = box()
    for mode in ["serial","parallel","reverse"]:
        inputs.append((f"{mode} 0 2\n"+obj((p,f[:-1])), "error 12 open 5 8 1\n"))
    for width in [1,2,4]:
        permissions = [*grants, "--grant", f"threads={width}"]
        command = [compiler, "run", ir, *flags, "--engine", engine, *permissions]
        actual = compare(command,inputs)
        # Keep stream diagnostics separate from the schedule-independent output.
        def payload(block):
            return [s for s in block.splitlines() if not s.startswith(("end ","buffer "))]
        blocks = actual.split(".\n")[:-1]
        assert len(blocks)==len(inputs)
        for i in range(0,len(inputs),3):
            a,b,c = map(payload,blocks[i:i+3])
            assert a==b==c
        print(f"{engine} threads={width} {len(inputs)} replies verified",flush=True)
        if engine=="native":
            sample(run,compiler,ir,flags,permissions,width,tmp)
    return 3*len(inputs)
