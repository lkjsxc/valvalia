"""Time matched QOI command invocations, including pipes, startup and IR loading."""
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

from check import compare, observe, requests, routes

SELECTED = ("edgecase/encode", "edgecase/decode", "noise-4/encode", "noise-4/decode")


def measure(work):
    commands, _ = routes(work)
    names = list(commands)
    orders = [names]  # One unmeasured warmup per route.
    for i in range(len(names)):
        order = names[i:] + names[:i]
        orders.extend([order, order[::-1]])

    for label, args, data, expected, invalid in requests(work, commands["C"]):
        if label not in SELECTED:
            continue
        print(label, "input bytes", len(data), "sha256", sha256(data).hexdigest())
        samples = {name: [] for name in names}
        for i, order in enumerate(orders):
            for name in order:
                actual, ns = observe(commands[name], args, data, invalid)
                compare(f"{label} {name} round {i}", actual, expected)
                if i:
                    samples[name].append(ns / 1_000_000)
                yield label, name, i
        for name, values in samples.items():
            center = median(values)
            mad = median(abs(x - center) for x in values)
            print(f"{label} {name} median_ms={center:.6f} mad_ms={mad:.6f} samples_ms={values}",
                  flush=True)


if __name__ == "__main__":
    expected = len(SELECTED) * 3 * 7
    done = set()
    try:
        for result in measure(Path(sys.argv[1]).resolve()):
            done.add(result)
        if len(done) != expected:
            raise ValueError("missing timing samples")
    except Exception as error:
        print(f"QOI timing failed after {len(done)}/{expected} runs: {error}", file=sys.stderr)
        raise
    print(f"QOI timing complete: {len(done)}/{expected} runs including {len(SELECTED) * 3} warmups")
