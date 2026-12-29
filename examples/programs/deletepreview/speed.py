"""Identical timed inputs, with independent expected plans and cost counts."""
import socket


def shapes(n):
    ids = [f"R{i:03d}" for i in range(n)]
    chain = ["t:" + ids[0]]
    fan = chain.copy()
    cross = []
    for i, child in enumerate(ids):
        if i:
            chain.append(f"t:{child},p:cascade:{ids[i-1]}")
            fan.append(f"t:{child},p:cascade:{ids[0]}")
        cross.append(f"t:{child},p:cascade:{ids[i-1]},q:cascade:{ids[i-2]}")
    for name, graph in (("chain", chain), ("fan", fan), ("cross", cross)):
        yield name, ";".join(graph), ids


def expected(name, rows, ids, repeats, variant):
    import oracle
    # On the ring the only jumps are one and two positions forward.
    # The shortest distance from R000 is therefore ceil(position/2).
    best = {ids[0]: (0, "-", "-")}
    for i, child in enumerate(ids[1:], 1):
        if name == "cross":
            depth = (i + 1) // 2
            parent = max(0, i - 2)
            best[child] = depth, ids[parent], "p" if i == 1 else "q"
        else:
            depth = i if name == "chain" else 1
            best[child] = depth, ids[i - 1 if name == "chain" else 0], "p"
    layers = 1 + max(d for d, _, _ in best.values())
    fields = sum(len(row[1]) for row in rows.values())
    ties = sum(1 for i in range(3, len(ids), 2)) if name == "cross" else 0
    proposals = len(ids) - 1 + ties
    visits = fields * (layers if variant == "scan" else 1)
    byte_count = 64 * layers + 24 * proposals
    retained = 2 * (fields + len(ids))
    counts = (visits*repeats, proposals*repeats, ties*repeats, retained, byte_count*repeats)
    return "\n".join(["counts " + " ".join(map(str, counts)), *oracle.preview(rows, best)])


def compare(engine, n, repeat, command, rust, graph, run, out):
    requests, tests = [], []
    for name, text, ids in shapes(n):
        for variant in ("scan", "index"):
            requests.append(f"{variant}|{repeat}|{text}|{ids[0]}\n")
            tests.append((name, variant, expected(name, graph(text), ids, repeat, variant)))
    data = "".join(requests).encode()
    (out / "speed-input").write_bytes(data)
    samples = []
    for label, argv in [("Rust", [rust, "timed"]), (engine, command)]:
        got = run(argv, data, timeout=1200)
        (out / f"speed-{label}").write_bytes(got)
        replies = got.decode().split("\n.\n")
        assert len(replies) == len(tests)+1 and not replies.pop()
        for reply, (name, variant, wanted) in zip(replies, tests):
            timing, body = reply.split("\n", 1)
            assert body == wanted, (label, name, variant, body, wanted)
            key, ns = timing.split()
            assert key == "ns" and int(ns) > 0
            samples.append((label, name, variant, ns, body.splitlines()[0]))
    print(f"host {socket.gethostname()} rows {n} repeat {repeat}")
    for sample in samples:
        print(*sample)
    print(f"PASS speed {engine} and Rust, {len(samples)} full comparisons")
