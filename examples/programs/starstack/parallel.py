"""Check both lowered task paths and observe only the native child we launch."""
import os
from pathlib import Path
import re
import subprocess
import time


def sites(ir):
    source = ir.read_text()
    assert source.startswith("valvalia-ir 1\n")
    bodies = re.split(r'(?m)^fn "', source)[1:]
    names = [body.partition('"')[0] for body in bodies]
    edges = [list(map(int, re.findall(r"(?m)^@\S+ call \d+ (\d+)", body)))
             for body in bodies]

    def step(n, target):
        hits = [m for m in edges[n] if names[m].startswith("$std::"+target+"<")]
        assert len(hits) == 1, (names[n], target, hits)
        return hits[0]

    pairs = set()
    for job in ("groups", "bands"):
        for width in ("two", "many"):
            name = "dispatch::"+width+"_"+job
            n = names.index(name)
            if width == "two":
                update = step(n, "task::update")
                assert any(names[m].startswith("$std::task::join") for m in edges[update])
                n = step(update, "task::spawn")
            else:
                n = step(n, "slice::par_for_each")
                n = step(n, "slice::par_chunks_mut_with")
                n = step(n, "slice::visit_chunks")
            match = re.findall(r"(?m)^(@\S+) par\n@\S+ call .+\n@\S+ call .+$", bodies[n])
            assert len(match) == 1 and n not in pairs, (name, n, match)
            pairs.add(n)
            print(f"{name} IR fn {n} {match[0]} paired")
    assert len(pairs) == 4


def sample(work, program, grant, slots, request, reply):
    copies = 96
    source = work/"repeat.in"
    target = work/"repeat.out"
    source.write_bytes(request*copies)
    observed = []
    with source.open("rb") as inp, target.open("wb") as out:
        with subprocess.Popen([program], stdin=inp, stdout=out) as child:
            tasks = Path("/proc")/str(child.pid)/"task"
            deadline = time.monotonic()+45
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native sample")
                    try:
                        count = len(os.listdir(tasks))
                    except FileNotFoundError:
                        break
                    if count:
                        observed.append(count)
                    time.sleep(0.0002)
                child.wait(timeout=2)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    assert child.returncode == 0 and target.read_bytes() == reply*copies
    # Sampling can miss a short-lived peer even when the grant permits one.
    assert observed
    print(f"native grant={grant} slots={slots} repeats={copies} "
          f"samples={len(observed)} peak Linux tasks={max(observed)}")


def compare_runs(engine, ir, rows, compiler, flags, grants, model, run, compare):
    sites(ir)
    cmd = [compiler, "run", ir, *flags, "--engine", engine, *grants]
    inputs = b"".join((s.encode(13)+"\n").encode() for s,_ in rows)
    serial = b"".join((s.encode(10)+"\n").encode() for s,_ in rows)
    pairs = [(sky.encode(13), expected) for sky,expected in rows]
    rust = run([model], inputs)
    compare("Rust workers", rust, pairs)
    reference = run([*cmd, "--grant", "threads=1"], serial)
    compare(engine+" serial", reference, pairs)
    assert reference == rust
    for width in (1,2,4):
        grant = ["--grant", f"threads={width}"]
        replies = run([*cmd, *grant], inputs)
        compare(f"{engine} threads={width}", replies, pairs)
        assert replies == reference
        print(f"{engine} grant={width} serial parity {len(rows)}/{len(rows)}")
        if engine == "native":
            program = ir.parent / f"native-{width}"
            run([compiler, "build", ir, *flags, *grants, *grant, "-o", program])
            for slots in (2,4):
                s,expected = next((s,w) for s,w in rows
                                  if s.slots == slots and s.w == 5 and s.reverse)
                sample(ir.parent, program, width, slots, (s.encode(13)+"\n").encode(),
                       (expected+"\n.\n").encode())
    print(f"{engine} threaded complete {len(rows)*3}/{len(rows)*3} replies")
