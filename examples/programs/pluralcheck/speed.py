"""Check all counters and full witnesses before exposing any durations."""
from oracle import evaluate, representatives, evidence
import platform


def samples():
    for name, a, b, m in [
        ("flat", "$x $x", "two $x$x", 179),
        ("early", "$x", "[=0|$bad|$x]", 179),
        ("late", "$x", "[=179|$bad|$x]", 179),
        ("repeated", "$x", "[=97|$x|[=97|$bad|[=97|$bad|$x]]]", 179),
        ("nested", "$x", "[%2=0|[%3=2|[%5=3|[%6=2|$bad|$x]|$x]|$x]|$x]", 179),
        ("billion", "$file$file", "[=999999999|$file|$file$file]", 10**9),
    ]:
        cover = representatives(a, b, m)
        for mode in ["scan", "check"] if m < 4096 else ["check"]:
            counts = range(m+1) if mode == "scan" else cover
            visits, failure = 0, None
            for n in counts:
                x, y = evaluate(a, n), evaluate(b, n)
                visits += x[3] + y[3]
                if failure is None and x[2] != y[2]:
                    failure = n
            ev = "pass\n" if failure is None else evidence(a, b, failure)
            expected = f"{len(counts)} {len(cover)} {m+1-len(counts)} {visits} {len(ev)}\n{ev}"
            yield name, f"{mode} {m}", a, b, expected


def profile(engine, here, work, cmd, model, run, frame):
    rows = list(samples())
    data = "".join(frame(mode, a, b) for _, mode, a, b, _ in rows).encode()
    rust = "".join(f"time {mode}\t{a}\t{b}\n" for _, mode, a, b, _ in rows).encode()
    profile_cmd = list(cmd)
    profile_cmd[2] = here / "profile.vva"
    profile_cmd.extend(["--grant", "clock"])
    (work / "profile.in").write_bytes(data)
    durations = {}
    for label, call, source in [(engine, profile_cmd, data), ("rust", [model], rust)]:
        result = run(call, source)
        (work / f"times-{label}").write_bytes(result)
        answers = result.decode().split(".\n")
        assert answers.pop() == "" and len(answers) == len(rows)
        durations[label] = []
        for (name, mode, _, _, expected), answer in zip(rows, answers):
            elapsed, report = answer.split(" ", 1)
            assert report == expected, (label, name, mode, report, expected)
            durations[label].append(int(elapsed))
    print(f"host {platform.node()} {platform.machine()} clock ns, scan loop only")
    print(f"scenario method M tested reps skipped visits bytes {engine} rust")
    for i, (name, mode, _, _, expected) in enumerate(rows):
        print(name, mode, expected.splitlines()[0], durations[engine][i], durations["rust"][i])
