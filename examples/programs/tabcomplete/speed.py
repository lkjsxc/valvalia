"""Only compare timing after the complete traces and counters agree."""
import platform
import sys
from pathlib import Path


def workloads(api):
    def sources(names, keys):
        return [(k, f"source {k}", api.commands(*rows)) for k, rows in zip(keys, names)]

    def seq(*items):
        return [(api.plain(raw), pos) for raw, pos in items]

    rare = [f"row{i:02}" for i in range(20)] + ["zero", "zebra"]
    yield "rare", sources([rare[::2], rare[1::2]], [9, 1]), seq(
        ("z", 1), ("ze", 2), ("zer", 3), ("zero", 4), ("zebr", 4), ("zebra", 3))
    shared = [f"item{i:02}{end}" for i in range(10) for end in ("x", "y")]
    yield "shared", sources([shared], [5]), seq(
        ("itemx", 4), ("itemy", 4), ("item3x", 4), ("itemy", 4), ("item2x", 4), ("item9y", 4))
    names = [f"key{i}" for i in range(8)]
    yield "duplicates", sources([names, names[::-1], names[2:] + names[:2]], [8, 2, 5]), seq(
        ("key", 3), ("key1", 3), ("key2", 4), ("key5", 3), ("key6", 3), ("key7", 4))


def expected(api, sources, sequence, mode):
    examined = copied = stale = 0
    output = ""
    for i, (line, pos) in enumerate(sequence):
        _, _, _, left, right = api.focus(line, pos)
        copied += len(left) + len(right)
        for key, tag, rows in sources:
            for row in rows:
                if mode == "scan" or row[2].startswith(left):
                    examined += 1
                if api.winners(line, pos, [(key, tag, [row])]):
                    copied += len(row[2])
                    stale += i == 0
        if i:
            hits = api.winners(line, pos, sources)
            output += f"matches {len(hits)}\n"
            for hit in hits:
                output += api.report(line, pos, [hit]).split("\n", 1)[1]
                output += api.splice(line, pos, hit[0])
    pages = len(sequence) * len(sources)
    builds = dict(scan=0, rebuild=pages, keep=len(sources))[mode]
    return f"counts {examined} {copied} {pages} {stale} {builds}\n{output}"


def measure(api, engine, rust):
    groups = list(workloads(api))
    data = api.n(len(groups))
    oracle = ""
    names = []
    for label, src, seq in groups:
        data += api.batch(seq, src)[1:]
        for plan in ("scan", "rebuild", "keep"):
            names.append((label, plan))
            oracle += expected(api, src, seq, plan)
    (api.TMP / "speed.in").write_text(data)
    times = {}
    cmd = api.command(engine, api.HERE / "speed.vva") + ["--grant", "clock"]
    for key, args in [("rust", [rust, "--speed"]), (engine, cmd)]:
        output = api.execute(args, data.encode()).decode().splitlines(keepends=True)
        trace = "".join(line for line in output if not line.startswith("ns "))
        api.compare(key, trace.encode(), oracle.encode())
        times[key] = [int(s.split()[1]) for s in output if s.startswith("ns ")]
        assert len(times[key]) == len(names) and min(times[key]) > 0
    print("host", platform.node(), platform.machine(), "elapsed ns")
    counts = [line for line in oracle.splitlines() if line.startswith("counts ")]
    for i, (label, plan) in enumerate(names):
        print(label, plan, engine, times[engine][i], "rust", times["rust"][i], counts[i])
    print(f"complete speed {engine} and Rust {len(names)}/{len(names)} traces")


if __name__ == "__main__":
    import check
    check.TMP.mkdir(parents=True, exist_ok=True)
    comparison = check.TMP / "speed-rust"
    check.execute(["rustc", "--edition=2021", "-O", check.HERE / "witness.rs", "-o", comparison])
    measure(check, sys.argv[1], comparison)
