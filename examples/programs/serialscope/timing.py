"""Clock only the scan and pairing calls. Validate complete traces before reporting."""
import platform
from statistics import median
import oracle


def measurement(engine, run, compare, compiler, flags, grants, here, tmp):
    order = [(name, kind) for name, _ in oracle.workloads() for kind in ("ticks", "jump")]
    cases = list(oracle.speeds())
    assert len(order) == len(cases) == 8
    # Rotate the first case on each pass. No time threshold on a shared host.
    indices = [(i+k) % len(order) for k in range(5) for i in range(len(order))]
    raw = "".join(cases[i][0] for i in indices).encode()
    (tmp / "measure.txt").write_bytes(raw)
    command = [compiler, "run", here / "main.vva", *flags, "--entry", "measure",
               "--engine", engine, *grants, "--grant", "clock"]
    reports = [(engine, run(command,raw))]
    if engine == "native":
        reports.append(("Rust", run([tmp / "rust", "--measure"], raw)))
    rows = []
    for label, output in reports:
        groups = output.split(b"@")
        assert groups[0] == b"" and len(groups) == len(indices)+1
        samples = [[] for _ in cases]
        for k,(i,group) in enumerate(zip(indices, groups[1:]),1):
            n, clock, body = group.split(b"\n",2)
            assert n == str(k).encode() and clock.startswith(b"ns ")
            compare(label+" timed",body,cases[i][1].split("\n",1)[1].encode())
            samples[i].append(int(clock[3:]))
        for key,sample,case in zip(order,samples,cases):
            assert len(sample) == 5 and min(sample) >= 0
            counts = case[1].splitlines()[1]
            rows.append(f"{label} {key[0]} {key[1]} ns={median(sample)} {counts} raw={sample}")
    reduced = run([compiler,"run",here/"fixtures"/"idle.vva",*flags,"--engine",engine,
                   "--grant","clock","--grant","out"]).splitlines()
    assert [int(line.split()[0]) for line in reduced] == [4096,2]
    print(f"host={platform.node()} machine={platform.machine()} median of five, ns")
    print(*rows,sep="\n")
    print(f"{engine} reduced visits and ns", *[s.decode() for s in reduced])
    return len(indices)*len(reports)+2
