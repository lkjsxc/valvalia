"""Independent fixtures. Run from the repository root."""
import argparse
from itertools import product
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


def exhaustive(book, s, t, counts=()):
    complete = []

    def visit(i, path):
        if i == len(s):
            total = sum(e[-1] for e in path)
            total += sum(t[2*a[4]+b[4]] for a, b in zip(path, path[1:]))
            complete.append((total, len(path), tuple(e[0] for e in path), path))
            return
        for e in choices(book, s, i, counts):
            visit(i+len(e[2]), path+[e])

    visit(0, [])
    return sorted(complete)[:2]


def show(paths, s, t):
    out = ""
    for total, n, ids, edges in paths:
        out += f"path {total} {n}\t{''.join(e[3] for e in edges)}\n"
        for i, e in enumerate(edges):
            out += describe(e, s, t[2*edges[i-1][4]+e[4]] if i else 0)
    return out


def grid():
    options = [("か", "蚊", 0, 0), ("か", "科", 1, 1), ("き", "木", 1, 0),
               ("かき", "柿", 0, 2)]
    for mask in range(16):
        words = [w for i, w in enumerate(options) if mask & (1 << i)]
        for length in range(5):
            for letters in product("かき", repeat=length):
                for t in [ZERO, COSTS]:
                    yield words, "".join(letters), t


def controls():
    for book in [KAMI, KAMI[::2]]:
        s = "かみを"
        yield line("A", book, COSTS, s), show(exhaustive(book, s, COSTS), s, COSTS)


def edit_cases(stage):
    yield KAMI, ["?", "+", "か", "+", "み", "+", "を", "-", 2, "+", "き", "-", 8, "-", 2]
    yield KAMI, ["+", "かみを", "-", 1, "+", "が", "-", 1, "+", "を", "-", 0]
    yield [], ["+", "a😀か", "-", 2, "+", "ん🍵", "+", ""]
    yield [("かみを", "全文", 0, 1)], ["+", "か", "+", "み", "+", "を"]

    if stage >= 7:
        yield KAMI, ["+", "かみを", "!", 2, 1, "!", 2, 1, "+", "かみを", "!", 1, 3]
        yield [("x", "X", 0, 2), ("y", "Y", 0, 1)], [
            "+", "yxxx😀", "!", 1, 1, "+", "x", "!", 1, 3, "+", "x"]
        yield [], ["+", "z", "!", 2, 1, "!", 1, 0, "!", 1, 1, "!", 0, 2, "?"]
        yield [("a", "同", 0, 0)]*2, ["+", "a", "!", 2, 1, "+", "a"]

    if stage >= 8:
        yield KAMI, ["~", "+", "かみを", "~", "!", 2, 1, "~", "!", 1, 1,
                     "!", 1, 3, "!", 1, 3, "~", "-", 3, "~"]
        yield [("a", "A", 0, 1)], ["+", "aaa", "!", 1, 1, "+", "aa", "!", 1, 3,
                                  "~", "-", 2, "~", "!", 1, 7, "~"]
        yield [], ["!", 1, 0, "~", "~", "+", "😀", "!", 1, 3, "~", "~"]


def partitions():
    yield [("かみを", "髪を", 1, 1)], ["+", "か", "+", "み", "+", "を", "-", 1, "+", "を"]
    yield KAMI, ["+", "かみを", "!", 2, 1, "~", "-", 2, "+", "みを"]
    yield [("a", "A", 0, 0), ("b", "B", 0, 0)], ["+", "ab", "-", 3, "!", 1, 1, "~"]
    yield [], ["+", "😀", "!", 2, 1, "!", 1, 0, "~"]
    # Even a global pair at the prefix would have pruned 髪.
    yield [KAMI[0], ("かみ", "神", 0, 0), *KAMI[1:]], [
        "+", "かみ", "+", "を", "-", 1, "+", "を", "!", 1, 4, "~"]


def faults():
    book = [("a", "A", 0, 2), ("aa", "合", 1, 2)]
    for kind in ("duplicate", "missing", "slot", "revision", "version", "range", "tail",
                 "price", "hit", "omission"):
        yield book, ["+", "a", "X", kind, "+", "a"]
    yield book, ["+", "a", "!", 1, 1, "+", "a", "-", 1, "X", "replay", "~"]


def batches(book, s, counts, width, prefix, rev, version):
    out = ""
    for slot in range(width):
        size = max([len(w[0]) for w in book[slot::width]], default=0)
        hits = []
        for i in range(len(s)):
            for j, _, k, v, c, b in choices(book, s, i, counts):
                if j < len(book) and j % width == slot and i + len(k) > prefix:
                    hits.append((i+len(k), j, i, b))
        tail = s[-size:] if size else ""
        out += f"batch {slot} {rev} {version} {prefix} {len(s)} {len(hits)}\t{tail}\n"
        for hi, j, lo, price in sorted(hits):
            out += f"match {hi} {j} {lo} {price}\n"
    return out


def session(book, ops, t=COSTS, width=0):
    s = out = ""
    rev = version = 0
    counts = [0]*len(book)
    history = []
    commands = iter(ops)
    for op in commands:
        old, start = rev, len(s)
        delivery = ""
        if op == "X":
            delivery, op = next(commands), next(commands)
        if op == "+":
            s += next(commands)
            rev += 1
        elif op == "-":
            n = next(commands)
            if n > len(s):
                out += "reject erase\n"
            else:
                s = s[:len(s)-n]
                rev += 1
        elif op == "!":
            rank, claimed = next(commands), next(commands)
            paths = exhaustive(book, s, t, counts)
            if claimed != rev:
                out += "reject stale\n"
            elif not 1 <= rank <= len(paths):
                out += "reject rank\n"
            else:
                history.append((s, counts[:]))
                _, _, ids, edges = paths[rank-1]
                out += "commit\t" + "".join(e[3] for e in edges) + "\nlearn"
                for j, word in enumerate(book):
                    if j in ids:
                        counts[j] += ids.count(j)
                        out += "\t" + word[1]
                out += "\n"
                s = ""
                rev += 1
        elif op == "~":
            if s:
                out += "reject busy\n"
            elif not history:
                out += "reject history\n"
            else:
                s, counts = history.pop()
                out += "undo\n"
                rev += 1
        else:
            assert op == "?"
        if old != rev and op in ("!", "~"):
            version += 1
        if width and old != rev:
            prefix = start if op == "+" else len(s) if op == "-" else 0
            if delivery:
                reason = "version" if delivery == "replay" else delivery
                out += f"reject batch {reason}\n"
            out += batches(book, s, counts, width, prefix, rev, version)
        out += f"state {rev} {len(s)} {version}\n"
        out += "uses" + "".join(f" {n}" for n in counts) + "\n"
        out += show(exhaustive(book, s, t, counts), s, t)
    return out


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
    yield b"D\t\xed\xa0\x80", "error utf8 2\n"
    yield b"D" * 32769, "error line 0\n"
    yield line("D", KAMI).replace("髪".encode(), b"\xf0\x9f"), "error utf8 12\n"

    if stage >= 2:
        for words, s in [(KAMI, "かみを🍣"), (twins, "がか\u3099"), ([], "🦊?"),
                         (KAMI, ""), (KAMI, "かみか")]:
            yield line("M", words, COSTS, s), "".join(
                describe(e, s) for i in range(len(s)) for e in choices(words, s, i)
            ) + "end\n"
        yield line("M", [], ZERO, "a"*257), "error length 7\n"

    if stage >= 3:
        for book, s, t in [(KAMI, "かみを", COSTS), (KAMI, "かみ", COSTS),
                           (twins, "かか", ZERO), ([], "", ZERO),
                           ([], "🐈β", (1000000,)*4),
                           ([("a", "A", 0, 1), ("aa", "AA", 0, 2)], "aa", ZERO)]:
            yield line("P", book, t, s), show(exhaustive(book, s, t), s, t)
        yield line("P", twins, ZERO, "か"*9), "error work 0\n"

    if stage >= 4:
        yield from controls()
        yield line("A", twins, ZERO, "かか"), show(exhaustive(twins, "かか", ZERO), "かか", ZERO)
        matrix = list(grid())
        assert len(matrix) == 992
        if stage < 6:
            for book, s, t in matrix:
                yield line("A", book, t, s), show(exhaustive(book, s, t), s, t)
        else:
            groups = {}
            for book, s, t in matrix:
                groups.setdefault((tuple(book), t), []).append(s)
            assert len(groups) == 32
            for (book, t), texts in groups.items():
                ordered = sorted(texts)
                assert len(set(ordered)) == 31
                yield line("V", book, t, *ordered), "".join(
                    show(exhaustive(book, s, t), s, t) for s in ordered)

    if stage >= 5:
        for book, s in [(KAMI + [("み", "実", 0, 0)], "かみを"), ([], ""),
                        (twins, "か\u3099か"), (KAMI, "🦊かみ?")]:
            matches = sorted((i+len(e[2]), e[0], i, e[3]) for i in range(len(s))
                             for e in choices(book, s, i) if e[0] < len(book))
            text = "".join(f"hit {end} {j} {start}\t{word}\n"
                           for end, j, start, word in matches)
            yield line("I", book, COSTS, s), text + show(exhaustive(book, s, COSTS), s, COSTS)

    if stage >= 6:
        for book, ops in edit_cases(stage):
            for mode in ("E", "F"):
                yield line(mode, book, COSTS, *ops), session(book, ops)
        yield line("E", [], ZERO, "?", "+", "x"*257), "error length 9\n"
        yield line("E", [], ZERO, *(["?"]*129)), "error commands 135\n"
        yield line("E", [], ZERO, "+") + b"\t\xff", "error utf8 8\n"

    if stage >= 9:
        for book, ops in partitions():
            for width in range(1, 5):
                yield line("B", book, COSTS, width, *ops), session(book, ops, width=width)
        for width in (0, 5):
            yield line("B", [], ZERO, width, "?"), "error range 7\n"

    if stage >= 10:
        for book, ops in faults():
            yield line("B", book, COSTS, 2, *ops), session(book, ops, width=2)
        yield line("B", [], ZERO, 1, "X", "price", "+", "x"), "error fixture 0\n"

    if stage >= 11:
        # Exercise both output strategies on the same short edits here.
        # speed.py checks the larger trials and the work counters separately.
        for book, ops in [
            ([("xななな", "X", 0, 0), ("なな", "N", 1, 1)], ["+", "xななな", "-", 1, "+", "な"]),
            ([("か", str(i), i % 2, i % 3) for i in range(16)], ["+", "かか"]),
        ]:
            for mode in ("E", "F"):
                yield line(mode, book, COSTS, *ops), session(book, ops)


def run(cmd, data=b"", timeout=300):
    p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=timeout)
    p.check_returncode()
    return p.stdout


def command(action, source, *args):
    return [COMPILER, action, source, "--no-store", "--library-dir",
            COMPILER.parent / "library", *args]


def ownership(args):
    folder = HERE / "ownership"
    codes = dict(alias="E0499", grow="E0502", index="E0382", local="E0515",
                 reply="E0515", temporary="E0597", join=None)
    files = {folder / f"{name}_{suffix}.vva" for name in codes for suffix in ("ok", "bad")}
    assert files == set(folder.glob("*.vva"))
    rust = WORK / "ownership.rs"
    binary = WORK / "ownership"
    for file in sorted(files):
        name, suffix = file.stem.split("_")
        body = file.read_text().replace("fn main() -> bool", "fn case() -> bool")
        if name == "join":
            # Rust's scope implicitly joins a dropped handle. Both variants pass.
            body = body.replace(
                "let (answer, local) = std::task::spawn(|| 7usize, || 2usize);",
                "std::thread::scope(|scope| { let answer = scope.spawn(|| 7usize); let local = 2usize;")
            body = body.replace("answer.join()", "answer.join().unwrap()").rstrip()[:-1] + "}) }\n"
        rust.write_text(body + "\nfn main() { assert!(case()); }\n")
        p = subprocess.run(["rustc", "--edition=2021", "-Awarnings", rust, "-o", binary],
                           capture_output=True, timeout=20)
        expected = codes[name] if suffix == "bad" else None
        if expected:
            assert p.returncode == 1 and f"error[{expected}]" in p.stderr.decode(), p.stderr
        else:
            p.check_returncode()
            assert run([binary]) == b""
        print(file.stem, "Rust", expected or "ran", flush=True)
    selected = folder.relative_to(Path.cwd())
    result = run(command("test", selected, "--engine", args.engine, "--jobs", "1")).decode()
    print(result, end="")
    assert "14 cases, 14 route checks, 0 pending" in result
    print(f"through {args.through} ownership expected 14 completed 14 results 28 missing 0 complete")


def worker_cases():
    # Keeping a single complete sentence per partition excludes the winner.
    book = [("a", "A", 0, 0), ("b", "B", 0, 0)]
    assert exhaustive(book, "ab", COSTS)[0][:3] == (0, 2, (0, 1))
    for word in book:
        assert exhaustive([word], "ab", COSTS)[0][0] == 9
    groups = [(w, b, ops) for b, ops in partitions() for w in range(1, 5)]
    groups.extend((2, b, ops) for b, ops in [*faults(), *edit_cases(8)])
    for width, book, ops in groups:
        expected = session(book, ops, width=width)
        for mode, args in (("B", [width]), ("T", [width, 0]), ("T", [width, 1])):
            yield line(mode, book, COSTS, *args, *ops), expected
    yield line("T", [], ZERO, 0, 0, "?"), "error range 7\n"
    yield line("T", [], ZERO, 2, 2, "?"), "error range 8\n"
    yield line("T", [], ZERO, 2, 1, "X", "price", "+", "x"), "error fixture 0\n"
    yield line("T", [], ZERO, 2, 1, "+") + b"\t\xff", "error utf8 10\n"


def check(args, grant=None):
    cases = list(worker_cases() if grant else fixtures(args.through))
    assert cases
    total = len(cases) + (32 * 30 if args.through >= 6 and not grant else 0)
    folder = WORK if not grant else WORK / f"threads-{grant}"
    folder.mkdir(exist_ok=True)
    extra = ["--grant", f"threads={grant}"] if grant else []
    if grant:
        print(f"threads={grant} slots=1..4 serial, scoped and reversed", flush=True)
    data = b"".join(x + b"\n" for x, _ in cases)
    expected = b"".join(y.encode() + b".\n" for _, y in cases)
    (folder / "cases.tsv").write_bytes(data)
    (folder / "expected.txt").write_bytes(expected)
    rust = WORK / "model"
    run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", rust])
    commands = [("rust", [rust]), (args.engine, command("run", HERE / "main.vva",
                "--engine", args.engine, "--grant", "input", "--grant", "out", *extra))]
    for who, cmd in commands:
        start = time.monotonic()
        actual = run(cmd, data)
        (folder / f"{who}.txt").write_bytes(actual)
        if actual != expected:
            got = actual.split(b"\n.\n")
            for i, (x, y) in enumerate(cases):
                if i >= len(got) or got[i] != y.encode()[:-1]:
                    raise AssertionError((who, i, x[:250], y[:450], got[i:i+1][0][:450] if i < len(got) else None))
            raise AssertionError(f"{who} extra data or bad terminator")
        print(f"{who} {total}/{total} exact in {len(cases)} records, {len(actual)} bytes, "
              f"{time.monotonic()-start:.3f}s including startup", flush=True)
    print(f"through {args.through} expected {total} completed {total} "
          f"results {2*total} missing 0 complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--suite", choices=("all", "product", "ownership", "workers"), default="all")
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--threads", type=int, choices=(1, 2, 4))
    options = parser.parse_args()
    if options.threads and options.suite != "workers":
        parser.error("select --suite workers for an individual grant")
    try:
        if options.suite in ("all", "product"):
            check(options)
        if options.through >= 12 and options.suite in ("all", "ownership"):
            ownership(options)
        elif options.suite == "ownership":
            parser.error("ownership starts at 12")
        if options.through >= 13 and options.suite in ("all", "workers"):
            for grant in ([options.threads] if options.threads else (1, 2, 4)):
                check(options, grant)
        elif options.suite == "workers":
            parser.error("workers starts at 13")
    except Exception:
        print(f"through {options.through} failed, incomplete comparison", flush=True)
        raise
