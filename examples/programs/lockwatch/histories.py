"""Two independent order choices, four mode bits, six stable shuffles."""
from itertools import product, combinations


def histories():
    for a, b in product(("XY", "YX"), repeat=2):
        for modes in product("RW", repeat=4):
            for left in combinations(range(4), 2):
                iters = [iter(zip(a, modes[:2])), iter(zip(b, modes[2:]))]
                trace = ["replay", "begin 1", "begin 2"]
                for i in range(4):
                    side = 0 if i in left else 1
                    name, mode = next(iters[side])
                    trace.append(f"request {1+side} {name} {mode}")
                yield "\n".join(trace + ["resolve"])
