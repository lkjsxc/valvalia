"""Compare each timed strip in full, keeping time outside the byte oracle."""
from io import BytesIO
import fixtures


def decode(blob, total, split):
    stream = BytesIO(blob)
    result = {}
    for i, size in enumerate((4, 6, 8)):
        count = (total + 2 - i) // 3 if split else total
        for reuse in ("false","true"):
            s, flag, n, ns = stream.readline().decode().split()
            if (int(s), flag, int(n)) != (size, reuse, count):
                raise ValueError("timing header")
            strip = stream.read(2*count)
            if len(strip) != 2*count:
                raise ValueError("short strip")
            result[size, reuse] = int(ns), strip
    if stream.read():
        raise ValueError("extra strip")
    return result


def measure(engine, count, run, compiler, here, work, split=False):
    data = fixtures.dot_batch(count, split)
    model = work / "rust-speed"
    run(["rustc", "-O", "--edition=2021", here / "speed.rs", "-o", model])
    rust = decode(run([model], input=data), count, split)
    actual = decode(run([compiler, "run", here / "bench.vva", "--engine", engine,
                         "--grant", "input", "--grant", "out", "--grant", "clock"],
                        input=data), count, split)
    for key, (elapsed, values) in actual.items():
        ns, reference = rust[key]
        if values != reference or reference != rust[key[0], "false"][1]:
            raise ValueError(f"coverage mismatch {key}")
        print(engine, *key, len(values)//2, sum(values), elapsed, "Rust", ns, "ns")
    print("complete 6/6 strips")


if __name__ == "__main__":
    import sys
    from check import run, COMPILER, HERE, WORK
    WORK.mkdir(parents=True, exist_ok=True)
    measure(sys.argv[1], int(sys.argv[2]), run, COMPILER, HERE, WORK)
