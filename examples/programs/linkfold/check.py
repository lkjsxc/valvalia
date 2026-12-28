"""Build an input batch, then compare each reply with both independent answers."""
import argparse
from itertools import permutations
import os
import shutil
from time import perf_counter, sleep
from pathlib import Path
from struct import pack
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/linkfold")
WORK.mkdir(parents=True, exist_ok=True)
COMPILER = os.environ["VALVALIA_COMPILER"]


def frame(b):
    return pack("<I", len(b)) + b


def name(s):
    return bytes([len(s)]) + s.encode("ascii")


def obj(sec=(), sym=(), rel=()):
    buf = pack("<2sBHH", b"L\x01", len(sec), len(sym), len(rel))
    for label, power, data in sec:
        buf += name(label) + pack("<BH", power, len(data)) + data
    for label, binding, section, value in sym:
        buf += name(label) + pack("<BBH", binding, section, value)
    for row in rel:
        buf += pack("<BHBHh", *row)
    return buf


def link(mode, *parts):
    return bytes([mode]) + b"".join(map(frame, parts))


def unit(*pairs):
    return obj([("t", 0, b"x")], [(s, b, 0, 0) for s, b in pairs])


def layout(parts):
    memory = bytearray()
    bases = {}
    report = ""
    for label, f, s, power, raw in sorted(
        (n, f, s, a, b) for f, sections in enumerate(parts)
        for s, (n, a, b) in enumerate(sections)
    ):
        memory += bytes(-len(memory) % (2 ** power))
        bases[f, s] = len(memory)
        report += f"map {label} {f} {s} {len(memory)} {len(raw)}\n"
        memory += raw
    return memory, bases, report


def patch(memory, place, kind, value):
    if kind == 2:
        for offset in (place, place + 2):
            memory[offset] = value % 256
            memory[offset+1] = memory[offset+1] & 240 | value // 256 % 16
            value //= 4096
    else:
        memory[place:place+2] = pack("<h", value-place) if kind else pack("<H", value)


def packed_image(memory, exports, report):
    entry = exports["_start"]
    blob = b"LF\1" + pack("<III", entry, len(memory), len(exports))
    for label, addr in sorted(exports.items()):
        blob += name(label) + pack("<I", addr)
        report += f"export {label} {addr}\n"
    blob += memory
    report += f"image {len(blob)} {entry} {len(memory)}\n"
    return report + blob.decode("latin1") + "\n"


def sample_image():
    parts = [[("t", 0, b"\xff\x10\0\0\0")], [("t", 2, b"\x01\xfe")]]
    a = obj(parts[0] + [("gone", 0, b"?")],
            [("_start", 3, 0, 1), ("f", 0, 0, 0), ("dead", 3, 1, 0)],
            [(0, 2, 0, 1, 0)])
    b = obj(parts[1], [("f", 3, 0, 0)])
    memory, bases, report = layout(parts)
    patch(memory, 2, 0, bases[1, 0])
    return (a, b), packed_image(memory, {"_start": 1, "f": bases[1, 0]}, report)


def programs():
    for a, b, op, value in [(30, 12, 2, 42), (4, 19, 3, -15), (13, 3, 4, 39)]:
        caller = obj([("t", 0, bytes([1, a, 5, 0, 0, op, 7, 0]))],
                     [("_start", 3, 0, 0), ("func", 0, 0, 0)], [(0, 3, 1, 1, 0)])
        callee = obj([("t", 0, bytes([1, b, 6, 255]))], [("func", 3, 0, 0)])
        yield link(10, caller, callee), f"print {value}\n"
    load = obj([("t", 0, bytes([8, 0, 0, 10, 7, 7, 0]))],
               [("_start", 3, 0, 0), ("v", 0, 0, 0)], [(0, 1, 0, 1, 0)])
    yield link(10, load, obj([("data", 0, b"X")], [("v", 3, 0, 0)])), "print 88\nprint 88\n"
    for cond, value in [(0, 14), (1, 31)]:
        branch = obj([("t", 0, bytes([1, cond, 9, 0, 0, 1, 31, 7, 0]))],
                     [("_start", 3, 0, 0), ("alt", 0, 0, 0)], [(0, 3, 1, 1, 0)])
        alt = obj([("t", 0, bytes([1, 14, 7, 0]))], [("alt", 3, 0, 0)])
        yield link(10, branch, link(65, alt)), f"print {value}\n"


def cases(stage):
    sample = obj([("t", 2, b"\x00\xff")], [("x", 3, 0, 1)], [(0, 0, 1, 0, -9)])
    yield b"\1" + sample, "L 1 1 1 1\nS t 4 [0, 255]\nY x 3 0 1\nR 0 0 1 0 -9\n"
    ends = [0, 1, 2, 3, 5, 7, 8, 9, 10, 12, 14, 15, 16, 17, 18, 20, 21, 23, 24, 26]
    for n in range(len(sample)):
        at = max(x for x in ends if x <= n)
        yield b"\1" + sample[:n], f"error short {at}\n"
    for i, kind, at in [(0, "magic", 0), (1, "version", 1), (8, "name", 7),
                        (9, "align", 9), (16, "bind", 16), (17, "definition", 17),
                        (21, "place", 20), (23, "kind", 23), (24, "symbol", 24)]:
        yield b"\1" + sample[:i] + b"\xff" + sample[i+1:], f"error {kind} {at}\n"
    yield b"\1" + sample + b"\0", "error extra 28\n"
    yield b"\1" + obj([], [("y", 0, 1, 0)]), "error reserved 10\n"

    if stage < 2:
        return
    a = unit(("a", 2), ("z", 1), ("b", 0), ("c", 3))
    b = unit(("a", 3), ("z", 1), ("d", 0), ("c", 3))
    c = unit(("a", 2), ("b", 2), ("e", 0))
    yield link(2, a, b, c), (
        "def z 0 1 1 0\ndef c 0 3 3 0\ndef a 1 0 3 0\ndef z 1 1 1 0\n"
        "undefined d 1 2\nduplicate c 1 3\ndef b 2 1 2 0\nundefined e 2 2\n")

    if stage < 3:
        return
    root = unit(("x", 0))
    archive = link(65, unit(("y", 3)), unit(("unused", 3)),
                   unit(("x", 3), ("y", 0)), unit(("x", 3)))
    other = link(65, unit(("x", 2)))
    yield link(3, root, archive, other), "pull 1 2\npull 1 0\n"
    yield link(3, archive, root, other), "pull 2 0\n"
    yield link(3, other, archive, root), ""

    if stage < 4:
        return
    parts = [[("z", 3, b"hi"), ("a", 0, b"1")],
             [("a", 2, b""), ("z", 1, b"xyz"), ("b", 0, b"q")]]
    yield link(4, *map(obj, parts)), layout(parts)[2]

    if stage < 5:
        return
    parts = [[("t", 0, b"\0\0\0\0\xff\xa5\xff\xc1")], [("t", 2, b"!")]]
    fixes = [(0, 0, 0, 0, 3), (0, 2, 1, 0, -9), (0, 4, 2, 0, 0x4321)]
    image, base, _ = layout(parts)
    for _, x, k, _, add in fixes:
        patch(image, x, k, base[1, 0] + add)
    yield link(5, obj(parts[0], [("foo", 0, 0, 0)], fixes),
               obj(parts[1], [("foo", 3, 0, 0)])), f"bytes {list(image)}\n"
    errors = [(0, 0, 0, 0, -1), (0, 2, 1, 0, -32768), (0, 4, 2, 0, -1)]
    yield link(5, obj(parts[0], [("zero", 1, 0, 0)], errors)), (
        "overflow zero 0 0 0\noverflow zero 0 0 2\noverflow zero 0 0 4\n")

    if stage < 6:
        return
    graph = obj([("t", 0, bytes(2))] * 4,
                [("_start", 3, 0, 0), ("end", 1, 1, 0), ("a", 1, 2, 0), ("b", 1, 3, 0)],
                [(s, 0, 0, j, 0) for s, j in enumerate([1, 0, 3, 2])])
    yield link(6, graph), "keep 0 0\nkeep 0 1\ndrop 0 2\ndrop 0 3\n"

    if stage < 7:
        return
    words = [b"end\0", b"weekend\0", b"weekend\0", b"tend\0", b"\0"]
    strings = obj([(".str", 0, w) for w in words], [("suffix", 3, 0, 1)])
    ref = obj([("t", 0, bytes(2))], [("suffix", 0, 0, 0)], [(0, 0, 0, 0, 0)])
    merged = b"weekend\0tend\0"
    offsets = "".join(f"string 0 {i} {merged.index(words[i])}\n" for i in [1, 2, 3, 0, 4])
    yield link(7, strings, ref), offsets + f"bytes {list(merged + pack('<H', 5))}\n"

    if stage < 8:
        return
    members = [
        [("a", 2, 0, 0), ("b", 2, 0, 0)],
        [("a", 4, 0, 7), ("b", 4, 0, 7)],
        [("a", 4, 0, 2), ("b", 4, 0, 2)],
        [("a", 3, 0, 1)],
    ]
    for perm in permutations(range(4)):
        files = [obj([("t", 0, b"!")], members[i]) for i in perm]
        yield link(8, *files), "".join(
            f"def a {f} 0 3 1\n" if i == 3 else f"def b {f} 1 4 7\n"
            for f, i in enumerate(perm) if i in (1, 3))
    tentative = obj([], [("b", 4, 0, 7)])
    use = obj([("t", 0, bytes(2))], [("b", 0, 0, 0)], [(0, 0, 0, 0, 0)])
    yield link(5, tentative, use), f"bytes {[2] + [0]*8}\n"

    if stage < 9:
        return
    inputs, reply = sample_image()
    yield link(9, inputs[0], link(65, inputs[1])), reply

    if stage < 10:
        return
    yield from programs()


    if stage < 11:
        return
    unsorted = obj([("t", 0, b"\0\1\2")],
                   [("z", 3, 0, 2), ("_start", 3, 0, 0), ("a", 3, 0, 1)])
    yield link(9, unsorted), packed_image(
        b"\0\1\2", {"_start": 0, "z": 2, "a": 1}, "map t 0 0 0 3\n")


def run(argv, data):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          timeout=45, check=True).stdout


def mutation(command):
    scratch = WORK / "wrong"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    path = scratch / "reloc.vva"
    source = path.read_text()
    good = "apply(Relative {}, value, &mut image.bytes, place, place)"
    bad = "apply(Relative {}, value, &mut image.bytes, place, image.bases[file][r.section])"
    assert source.count(good) == 1
    path.write_text(source.replace(good, bad))
    data, expected = next(programs())
    oracle = (expected + ".\n").encode()
    for wrong in (False, True):
        argv = command.copy()
        if wrong:
            argv[2] = scratch / "main.vva"
        got = run(argv, frame(data))
        if wrong:
            assert got != oracle and got == b"error bad-instruction 11\n.\n", got
        else:
            assert got == oracle, got
        print("section base" if wrong else "patch place", got.splitlines()[0].decode())


def workload(count):
    files, exports = [], {}
    memory = bytearray()
    for f in range(count):
        symbols, fixes = [], []
        for i in range(100):
            label = f"s{f:03d}_{i:02d}" if i or f else "_start"
            exports[label] = len(memory)
            symbols.append((label, 3, 0, 8*i))
            p = len(memory)
            memory += bytes(8)
            for x, k, add in [(0, 1, 0), (2, 1, -3), (4, 2, 1)]:
                fixes.append((0, 8*i+x, k, i, add))
                patch(memory, p+x, k, p+add)
        files.append(obj([("t", 0, bytes(800))], symbols, fixes))
    binary = packed_image(memory, exports, "")[0:-1].encode("latin1")
    return frame(link(11, *files)), binary[binary.index(b"LF\1"):] + b"\n.\n"


def timed(argv, data, expected):
    start = perf_counter()
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                            check=True, timeout=10800)
    elapsed = perf_counter()-start
    if result.stdout != expected:
        raise SystemExit(f"speed answer differs, got {len(result.stdout)} bytes")
    return elapsed


def benchmark(command, engine, model, count=400):
    data, expected = workload(count)
    if engine == "native":
        native = WORK / "program"
        run([COMPILER, "build", command[2], "--grant", "input",
             "--grant", "out", "-o", native], b"")
        command = [native]
    rust = timed([model], data, expected)
    empty = timed(command, b"", b"")
    full = timed(command, data, expected)
    print(f"{count} objects {len(expected)} bytes Rust {rust:.4f}s {engine} "
          f"empty {empty:.4f}s full {full:.4f}s delta {full-empty:.4f}s "
          f"ratio {(full-empty)/rust:.2f}", flush=True)


def profile(engine, count):
    data, expected = workload(count)
    command = [COMPILER, "run", HERE / "profile.vva", "--engine", engine,
               "--grant", "input", "--grant", "out", "--grant", "clock"]
    raw = subprocess.run(command, input=data, stdout=subprocess.PIPE,
                         check=True, timeout=10800).stdout
    times, _, image = raw.partition(b"\n")
    if image != expected[:-3]:
        raise SystemExit(f"profile failed {times!r}")
    print(f"{engine} {count} objects in ns", times.decode(), flush=True)


def refusal(argv, reason):
    result = subprocess.run(argv, capture_output=True, timeout=45)
    diagnostic = (result.stdout + result.stderr).decode()
    if result.returncode <= 0 or reason not in diagnostic:
        raise SystemExit(f"expected {reason} in {argv}: {diagnostic}")
    return diagnostic.splitlines()[0]


def ownership(engine):
    cases = [
        ("replace", "E0506", ":4:5: E_BORROW object conflicts"),
        ("table", "E0499", ":5:18: E_BORROW table conflicts"),
        ("members", "E0597", ":2:23: E_BORROW archive conflicts"),
        ("writer", "E0382", ":6:5: E_MOVE writer.image"),
        ("section", "E0515", ":1:1: E_BORROW local conflicts"),
    ]
    for label, rust_error, vva_error in cases:
        bad = HERE / "ownership" / f"{label}_bad.vva"
        good = HERE / "ownership" / f"{label}_ok.vva"
        binary = WORK / label
        rust = ["rustc", "--edition=2021", "-o", binary]
        refusal(rust + [bad], f"error[{rust_error}]")
        diagnostic = refusal([COMPILER, "check", bad], vva_error)
        run(rust + [good], b"")
        if run([binary], b"") or run([COMPILER, "run", good, "--engine", engine], b""):
            raise SystemExit(f"unexpected passing twin output for {label}")
        print(f"{label}: Rust {rust_error}, {diagnostic}, both twins ran", flush=True)


def submissions(mode):
    inputs, answer = sample_image()
    # The second archive member also defines f, but the earlier one wins.
    archive = link(65, inputs[1], unit(("f", 3)))
    yield link(mode, *inputs), answer
    yield link(mode, inputs[0], archive), answer
    yield link(mode, b"L\x03", b"X"), "error version 1\n"
    yield link(mode, inputs[0], b"X"), "error magic 0\n"

    # Resolve two independent references through members on opposite
    # sides of the split. Padding and symbol order affect the image.
    sections = [[("t", 0, bytes(4))], [("t", 1, b"A")], [("t", 3, b"B")]]
    root = obj(sections[0], [("_start", 3, 0, 0), ("f", 0, 0, 0), ("g", 0, 0, 0)],
               [(0, 0, 0, 1, 0), (0, 2, 1, 2, 0)])
    f = obj(sections[1], [("f", 3, 0, 0)])
    g = obj(sections[2], [("g", 3, 0, 0)])
    memory, bases, report = layout(sections)
    patch(memory, 0, 0, bases[1, 0])
    patch(memory, 2, 1, bases[2, 0])
    index = {"_start": 0, "f": bases[1, 0], "g": bases[2, 0]}
    yield link(mode, root, link(65, f), link(65, g), obj()), packed_image(memory, index, report)


def observe_threads(executable, data, expected):
    # Sample only our linked program. Repeating the batch gives the Linux
    # scheduler many chances to run the observer while a worker is alive.
    source, result = WORK / "thread.in", WORK / "thread.out"
    copies = 64
    source.write_bytes(data * copies)
    peak = 0
    with source.open("rb") as inp, result.open("wb") as out:
        with subprocess.Popen([executable], stdin=inp, stdout=out) as proc:
            tasks = Path(f"/proc/{proc.pid}/task")
            deadline = perf_counter() + 30
            try:
                while proc.poll() is None and peak < 2 and perf_counter() < deadline:
                    try:
                        peak = max(peak, len(os.listdir(tasks)))
                    except FileNotFoundError:
                        break
                    sleep(0.0001)
                proc.wait(timeout=max(0.1, deadline-perf_counter()))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    if proc.returncode or result.read_bytes() != expected * copies:
        raise SystemExit("native thread observation changed the linked result")
    if peak < 2:
        raise SystemExit("no simultaneous native worker observed")
    print(f"native Linux tasks observed {peak}", flush=True)


def threaded(engine, command, model):
    expected = b"".join((s + ".\n").encode("latin1") for _, s in submissions(9))
    serial = b"".join(frame(b) for b, _ in submissions(9))
    if run([model], serial) != expected or run(command, serial) != expected:
        raise SystemExit("sequential thread fixture differs from oracle")
    paired = b"".join(frame(b) for mode in (13, 14) for b, _ in submissions(mode))
    if run(command + ["--grant", "threads=2"], paired) != expected * 2:
        raise SystemExit("paired decode differs from sequential image or diagnostic")
    if engine == "native":
        program = WORK / "pair-program"
        run([COMPILER, "build", command[2], "--grant", "input", "--grant", "out",
             "--grant", "threads=2", "-o", program], b"")
        observe_threads(program, paired, expected * 2)
    print(f"{engine} forward and reverse match sequential replies", flush=True)


def check(engine, stage):
    examples = list(cases(stage))
    data = b"".join(frame(b) for b, _ in examples)
    expected = "".join(s + ".\n" for _, s in examples).encode("latin1")
    (WORK / "requests").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    model = WORK / "model"
    run(["rustc", "-O", "--edition=2021", HERE / "model.rs", "-o", model], b"")
    command = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out"]
    for label, argv in [("Rust", [model]), (engine, command)]:
        got = run(argv, data)
        (WORK / label).write_bytes(got)
        if got != expected:
            a, b = got.split(b".\n"), expected.split(b".\n")
            i = next(j for j in range(max(len(a), len(b))) if a[j:j+1] != b[j:j+1])
            raise SystemExit(f"{label} case {i} got {a[i:i+1]!r} expected {b[i:i+1]!r}")
    if stage >= 10:
        mutation(command)
    if stage >= 12:
        ownership(engine)
    if stage >= 13:
        threaded(engine, command, model)
    if stage >= 11:
        benchmark(command, engine, model)
    print(f"PASS {engine} through {stage}, {len(examples)} replies match Rust and Python")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--through", type=int, choices=range(1, 14))
    action.add_argument("--profile", type=int, choices=range(1, 401), metavar="OBJECTS")
    args = parser.parse_args()
    if args.profile:
        profile(args.engine, args.profile)
    else:
        check(args.engine, args.through)
