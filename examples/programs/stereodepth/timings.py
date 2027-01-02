"""Time complete scoring passes with input and output outside the interval."""
import platform
from statistics import median
from pathlib import Path

import oracle


def grid():
    for r in (0, 1, 2):
        w, h = 9, 7
        a = [255*(i%w%2) for i in range(w*h)]
        b = [255-x for x in a]
        stripes = oracle.Scene(w, h, 3, r, 2, a, b)
        flat = oracle.Scene(w, h, 3, r, 2, [118]*(w*h), [118]*(w*h))
        texture = oracle.textured(w, h, 3, r, 2)
        for name, p in (("stripes", stripes), ("constant", flat), ("texture", texture)):
            for variant in range(3 if r == 0 else 2):
                yield name, p, variant


def report(p, variant, graph):
    edges = [(i*(p.d+1)+d+1, c) for i, cell in enumerate(graph[0]) for d, _, c, _ in cell]
    side = 2*p.r+1
    removals = retained = 0
    if variant == 0:
        differences = additions = len(edges)*side**2
    else:
        widths = [p.w-d for d in range(p.d+1) if p.w-d >= side]
        columns = sum(n-side+1 for n in widths)
        retained = 8*columns*(side+1)
        differences = p.h*sum(widths)
        additions = differences + p.h*columns
        removals = p.h*(columns-len(widths)) + (p.h-side)*columns
        if variant == 1 and p.r == 0:
            additions = removals = 0
    return (f"work {differences} {additions} {removals}\n"
            f"bytes {retained} {p.w*p.h*64} {p.w*p.h*(p.d+1)*8}\n"
            f"scores {len(edges)} {sum(c for _, c in edges)} {sum(i*(c+1) for i, c in edges)}\n")


def cases():
    for _, p, v in grid():
        yield p.request(11, v), report(p, v, p.graph())


def checked_times(run, command, data, expected):
    records = run(command, data).split(b".\n")
    if len(records) != len(expected)+1 or records[-1]:
        raise ValueError("timing record count")
    times = []
    for i, (record, answer) in enumerate(zip(records, expected)):
        ns, body = record.split(b"\n", 1)
        if body != answer or not ns.startswith(b"ns "):
            raise ValueError(f"timed case {i} differs from full output")
        samples = list(map(int, ns.split()[1:]))
        if len(samples) != 3 or min(samples) <= 0:
            raise ValueError(f"invalid interval {samples}")
        times.append(median(samples))
    return times


def benchmark(run, command, engine, rust, work):
    examples = list(grid())
    data = "".join(p.request(11, v)+"\n" for _, p, v in examples).encode()
    wanted = []
    for _, p, v in examples:
        graph = p.graph()
        wanted.append((report(p, v, graph)+p.report(graph)).encode())
    actual = checked_times(run, command + ["--grant", "clock"], data, wanted)
    reference = checked_times(run, [rust, "--profile"], data, wanted)
    print(f"host {platform.node()} {platform.machine()} median ns of 3", flush=True)
    output = ["scene radius variant engine_ns rust_ns differences additions subtractions retained candidates audit"]
    for i, (name, p, v) in enumerate(examples):
        label = ("fresh", "running", "general")[v]
        counts, sizes = wanted[i].decode().splitlines()[:2]
        output.append(f"{name} {p.r} {label} {actual[i]} {reference[i]} {counts[5:]} {sizes[6:]}")
    result = "\n".join(output)+"\n"
    (work / f"{engine}.timings").write_text(result)
    print(result, end="")
    print(f"timed {engine} expected=21 completed={len(actual)} results={len(reference)} Rust tables complete", flush=True)
