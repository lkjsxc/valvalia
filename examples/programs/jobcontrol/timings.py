"""Check both workloads independently of their timings."""
import platform


def scenario(width, rounds):
    requests = []
    for _ in range(rounds):
        requests.extend((i, 257) for i in range(width) for _ in range(2))
        requests.extend((i, 256) for i in range(width))
    requests.extend((i, (i*7+3) % 256) for i in reversed(range(width)))
    return requests


def expected(case, mode):
    visits = saved = size = 0
    queries = []
    for width, rounds in case:
        states = [256] * width
        last, changed, release, first = 256, 1, 0, 0
        requests = scenario(width, rounds)
        for at, (i, value) in enumerate(requests, 2):
            saved += not mode or states[i] != value
            size += 7
            visits += 1 + (0 if mode else width) + (not first)
            states[i] = value
            active = states.count(256)
            live = active + states.count(257)
            current = 256 if active else 257 if live else 0
            if current != last:
                changed, last = at, current
            if not active and not release:
                release = at
            if not first and current != (states[-1] if states[-1] >= 256 else 0):
                first = at
            if (at-1) % 16 == 0 or at == len(requests) + 1:
                queries.extend((active, live, changed, release, first, states[-1]))
                visits += 1
    return f"{mode} {visits} {saved} {size} {queries}"


def check(rows, rust, engine):
    shapes = [[(32, 1)], [(8, 5)], [(i % 3 + 1, 0) for i in range(16)], [(16, 2)]]
    labels = ["long", "stops", "short", "skew"]
    table = []
    for who, data in [(engine, rows), ("Rust", rust)]:
        lines = data.decode().splitlines()
        assert len(lines) == 8
        for i, line in enumerate(lines):
            shape, mode = divmod(i, 2)
            output, ns = line.rsplit(" ", 1)
            assert output == expected(shapes[shape], mode), (who, i, output)
            assert int(ns) > 0
            table.append((who, labels[shape], *output.split()[:4], ns))
    print(platform.node(), "engine shape incremental visits saved reply-bytes ns")
    for row in table:
        print(*row)
