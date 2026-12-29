"""Independent fixtures. Run from the repository root."""
import argparse
from pathlib import Path
import os
import subprocess
import time

HERE = Path(__file__).resolve().parent
WORK = Path("target/kanaconvert").resolve()
WORK.mkdir(exist_ok=True, parents=True)
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
COSTS = (0, 4, 0, 0)
ZERO = (0,) * 4
KAMI = [("かみ", "紙", 0, 0), ("かみ", "髪", 1, 1), ("を", "を", 1, 0)]


def line(mode, words=(), costs=COSTS, *args):
    fields = [mode, *costs, len(words), *(x for w in words for x in w), *args]
    return "\t".join(map(str, fields)).encode()


def dump(words, costs=COSTS):
    answer = "costs " + " ".join(map(str, costs)) + "\n"
    for i, (k, v, c, b) in enumerate(words):
        answer += f"id {i} {c} {b}\t{k}\t{v}\n"
    return answer


def choices(book, s, i, counts=()):
    for j, (key, value, c, b) in enumerate(book):
        if s.startswith(key, i):
            yield j, i, key, value, c, max(0, b - (counts[j] if counts else 0))
    yield len(book) + i, i, s[i], s[i], 0, 9


def describe(edge, s, fee=0):
    j, i, k, v, c, b = edge
    first = len(s[:i].encode())
    return (f"word {j} {i} {i+len(k)} {first} {first+len(k.encode())} "
            f"{c} {b} {fee}\t{k}\t{v}\n")


def fixtures(stage):
    yield (HERE / "fixtures/kami.tsv").read_bytes().rstrip(b"\n"), dump(KAMI)
    yield line("D"), dump([])
    twins = [("か", "蚊", 0, 0)] * 2 + [("か\u3099", "が", 1, 1000000)]
    yield line("D", twins, ZERO), dump(twins, ZERO)
    for word, error in [
        (("", "a", 0, 1), "word 7"), (("a", "", 0, 0), "word 8"),
        (("a", "b", 2, 1), "range 9"), (("a", "b", 1, -1), "number 10"),
        (("a" * 33, "b", 0, 1), "word 7"), (("a", "b" * 65, 0, 1), "word 8"),
        (("a", "b", 0, 1000001), "range 10"),
    ]:
        yield line("D", [word]), f"error {error}\n"
    yield line("D", [], (0, 1, -1, 2)), "error number 4\n"
    yield line("D", [twins[0]] * 97), "error range 6\n"
    yield line("D") + b"\t", "error extra 7\n"
    yield b"D\t0\t0", "error missing 4\n"
    yield b"D\t\xed\xa0\x80", "error utf8 0\n"
    yield b"D" * 32769, "error line 0\n"

    if stage >= 2:
        for words, s in [(KAMI, "かみを🍣"), (twins, "がか\u3099"), ([], "🦊?"),
                         (KAMI, ""), (KAMI, "かみか")]:
            yield line("M", words, COSTS, s), "".join(
                describe(e, s) for i in range(len(s)) for e in choices(words, s, i)
            ) + "end\n"
        yield line("M", [], ZERO, "a"*257), "error length 7\n"


def run(cmd, data=b"", timeout=50):
    p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=timeout)
    p.check_returncode()
    return p.stdout


def command(action, source, *args):
    return [COMPILER, action, source, "--no-store", "--library-dir",
            COMPILER.parent / "library", *args]


def check(args):
    cases = list(fixtures(args.through))
    assert cases
    data = b"".join(x + b"\n" for x, _ in cases)
    expected = b"".join(y.encode() + b".\n" for _, y in cases)
    (WORK / "cases.tsv").write_bytes(data)
    (WORK / "expected.txt").write_bytes(expected)
    rust = WORK / "model"
    run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", rust])
    commands = [("rust", [rust]), (args.engine, command("run", HERE / "main.vva",
                "--engine", args.engine, "--grant", "input", "--grant", "out"))]
    for who, cmd in commands:
        start = time.monotonic()
        actual = run(cmd, data)
        (WORK / f"{who}.txt").write_bytes(actual)
        if actual != expected:
            got = actual.split(b"\n.\n")
            for i, (x, y) in enumerate(cases):
                if i >= len(got) or got[i] != y.encode()[:-1]:
                    raise AssertionError((who, i, x[:250], y[:450], got[i:i+1][0][:450] if i < len(got) else None))
            raise AssertionError(f"{who} extra data or bad terminator")
        print(f"{who} {len(cases)}/{len(cases)} exact, {len(actual)} bytes, "
              f"{time.monotonic()-start:.3f}s including startup", flush=True)
    print(f"through {args.through} expected {len(cases)} completed {len(cases)} "
          f"results {2*len(cases)} missing 0 complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, choices=range(1, 3), required=True)
    options = parser.parse_args()
    try:
        check(options)
    except Exception:
        print(f"through {options.through} failed, incomplete comparison", flush=True)
        raise
