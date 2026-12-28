"""Runtime-only command batches, repeated in one compiler invocation."""
from statistics import median

from reference import simulate


def workloads():
    sparse = []
    for i in range(200):
        sparse.append("new")
        if i % 2:
            sparse.append(f"p {i} {i % 20 * 9 - 90} {i // 20 * 18 - 90}")
            sparse.append(f"v {i} 2 -1")
    sparse += ["tick", "tick"]
    dense = [f"spawn {i % 3} {i % 2} 0 0 1 10 3" for i in range(64)]
    dense += ["tick", "tick"]
    churn = []
    for i in range(50):
        # Retire the previous generation, detach one component before
        # removal and recycle its slot at this same command boundary.
        if i:
            key = (i - 1) // 3 + (i - 1) % 3 * 256
            churn.extend([f"unvel {key}", f"remove {key}"])
        churn.extend(["spawn 1 0 -2 1 7 50 8", "tick"])
    for name, commands in [("sparse", sparse), ("dense", dense), ("churn", churn)]:
        yield name, "\n".join(commands) + "\n"


def measure(command, rust, run, compare, repeats=3):
    scenes = dict(workloads())
    expected = {}
    for name, scene in scenes.items():
        expected[name] = simulate(scene)
        compare("serial " + name, expected[name], run([rust], scene))
    expected_order = list(scenes) * repeats
    text = "".join(scenes[name] + "stop\n" for name in expected_order)
    output = run(command + ["--entry", "timed", "--grant", "clock"], text)
    samples = {key: [] for key in scenes}
    for name in expected_order:
        trace, marker, rest = output.partition("elapsed ")
        if not marker:
            raise SystemExit("missing timing for " + name)
        compare(name, expected[name], trace)
        elapsed, _, output = rest.partition("\n")
        samples[name].append(int(elapsed) / 1e6)
    compare("unconsumed timing output", "", output)
    for name, times in samples.items():
        print(f"{name} median {median(times):.3f} ms, samples {times}, "
              f"{len(expected[name].splitlines())} records")
