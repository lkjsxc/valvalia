"""Independent work counts and external wall times. No in-program clock."""
from time import perf_counter


def trials():
    for mode in ("history", "saved"):
        for schedule in ("immediate", "burst", "wrong"):
            yield mode, schedule


def expected(mode, schedule):
    immediate = schedule == "immediate"
    batch = 1 if immediate else 8
    replay = schedule != "burst"
    retained = 96 if mode == "history" else batch
    updates = corrected = frames = simulated = 0
    for t in range(1, 97):
        live = (t-1) % batch + 1
        updates += 1
        simulated += t if mode == "history" else 1
        frames += live
        if t % batch == 0:
            updates += 1
            frames += batch
            if replay:
                corrected += 1
                simulated += t if mode == "history" else batch
    volume = 2 * (13 * updates + 18 * frames)
    score = {"burst": "0 0", "wrong": "0 48", "immediate": "48 48"}[schedule]
    return f"speed {2*simulated} {2*retained} {2*corrected} {volume} {updates} {score}\n"


def measure(run, compare, cmd, rust, engine):
    for mode, schedule in trials():
        data = f"bench {mode} {schedule}\n"
        target = expected(mode, schedule)
        start = perf_counter()
        output = run(cmd, data)
        elapsed = perf_counter()-start
        compare(data, output, target)
        start = perf_counter()
        output = run([rust, mode, schedule])
        control = perf_counter()-start
        compare("Rust " + data, output, target)
        print(engine, mode, schedule, f"{elapsed:.6f}", f"{control:.6f}", target.strip(), flush=True)
