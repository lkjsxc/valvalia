"""The timed interval starts with a decoded grid and ends before formatting."""
from oracle import Model, archive


def patterns():
    diag = {17 * i for i in range(16)}
    data = bytes((i * 19 + i // 256) % 256 for i in range(4096))
    for name, lost in [("diagonal", diag),
                       ("chain", diag | {i + 1 for i in diag if i != 255}),
                       ("rectangle", {0, 15, 240, 255})]:
        yield name, archive(data, 16, 16, lost)


def expected(frame):
    m = Model(frame)
    offers = puts = rounds = scanned = updates = 0
    while True:
        seen = sum(b is not None for b in m.cells.values())
        scanned += 2 * m.width * seen
        start = len(m.log)
        assert m.step()
        rounds += 1
        offers += sum(s.startswith("offer ") for s in m.log[start:])
        have = sum(b is not None for b in m.cells.values())
        if have == seen:
            break
        updates += 1
        puts += have - seen
    base = 56 * rounds + 32 * offers
    traffic = base + 56 * updates + 96 * puts
    return (f"work {scanned} {offers} {puts} {rounds} {base}",
            f"work {2 * m.width * seen} {offers} {puts} {rounds} {traffic}",
            Model(frame).restore(False).strip())


def measure(engine, run, compare, cmd, rust):
    samples = list(patterns())
    data = "".join(frame for _, frame in samples)
    answers = [expected(frame) for _, frame in samples]
    for label, command in [(engine, [*cmd, "--entry", "timed", "--grant", "clock"]),
                           ("Rust", [rust, "timed"])]:
        result = run(command, data, timeout=180).splitlines()
        assert len(result) == 6 * len(samples)
        rows = iter(result)
        for (name, _), (fresh, keep, final) in zip(samples, answers):
            for mode, counts in [("fresh", fresh), ("keep", keep)]:
                kind, nanos = next(rows).split()
                assert kind == mode and int(nanos) > 0
                compare("counts", next(rows), counts)
                compare("timed result", next(rows), final)
                print("timing", label, name, kind, nanos, counts, flush=True)
