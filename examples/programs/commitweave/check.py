"""Cumulative, byte-exact Commit Weave checks. Run from the repository root."""
import argparse
from oracle import Model, frame, sha, unpack
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def digest_cases():
    commands, answers = [], []
    for size in [0, 3, 55, 56, 63, 64, 65, 119, 120, 257]:
        data = bytes(33 + i % 93 for i in range(size))
        commands.append(b"splits " + data + b"\n")
        answers.extend(f"{i} {sha(data)}\n".encode() for i in range(size + 1))
    return b"".join(commands), b"".join(answers)


def objects():
    blob = frame(b"B", b"hi\0\xff")
    entry = b"Bz\0" + sha(blob).encode()
    tree = frame(b"T", entry)
    head = sha(tree).encode() + (45).to_bytes(8, "big")
    root = frame(b"C", head + b"\0first")
    merge = frame(b"C", head + b"\2" + sha(root).encode()*2 + b"merge")
    good = [frame(b"B", b""), blob, frame(b"T", b""), tree, root, merge]
    bad = [(b"", "short 0"), (b"C", "short 1"), (blob[:-1], "length 1"),
           (frame(b"?", b""), "tag 0"), (frame(b"T", b"Q"), "kind 5"),
           (frame(b"T", b"Babc"), "nul 6"), (frame(b"T", b"B..\0"), "label 6"),
           (frame(b"T", entry[:-1]), "short 8"), (frame(b"T", entry*2), "order 49"),
           (frame(b"T", entry[:-1]+b"g"), "hex 47"), (frame(b"C", head), "short 53"),
           (frame(b"C", head[:-1]), "short 45"), (frame(b"C", head+b"\1"), "short 54")]
    script = "".join(f"record {b.hex()}\n" for b in good + [x for x, _ in bad])
    answers = "".join(f"record {sha(b)} {b.hex()}\n" for b in good)
    answers += "".join(f"error {error}\n" for _, error in bad)
    return script.encode(), answers.encode()


def loose_cases(store):
    # Include a fan-out directory with two distinct objects.
    seen = {}
    for n in range(257):
        raw = frame(b"B", n.to_bytes(2, "big"))
        prefix = sha(raw)[:2]
        if prefix in seen:
            break
        seen[prefix] = raw
    records = [seen[prefix], raw, frame(b"T", b""), raw]
    commands, answers = [], []
    for raw in records:
        store[sha(raw)] = raw
        commands.append(f"put {raw.hex()}")
        answers.append(f"put {sha(raw)}")
    commands.append("list")
    for key in sorted(store):
        answers.append(f"loose {key}")
    for key in sorted(store):
        commands.append(f"read {key}")
        answers.append(f"read {key} {store[key].hex()}")
    return ("\n".join(commands)+"\n").encode(), ("\n".join(answers)+"\n").encode()


def verify_folder(root, store):
    want = {f"{k[:2]}/{k[2:]}": b for k, b in store.items()}
    got = {str(f.relative_to(root)): f.read_bytes()
           for f in root.rglob("*") if f.is_file() and f != root / "objects.cwp"}
    if got.keys() != want.keys():
        raise AssertionError(f"unexpected or absent loose objects: {got.keys() ^ want.keys()}")
    for path, raw in want.items():
        compare(path, got[path], raw)


def rust(work, script):
    compiler = os.environ.get("RUSTC", str(Path.home() / ".cargo/bin/rustc"))
    exe = work / "model"
    subprocess.run([compiler, "--edition=2021", HERE / "model.rs", "-o", exe],
                   check=True, timeout=45)
    return subprocess.run([exe], input=script, stdout=subprocess.PIPE,
                          check=True, timeout=60).stdout


def compare(label, got, expected):
    if got != expected:
        n = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b),
                 min(len(got), len(expected)))
        raise AssertionError(f"{label} at byte {n}: got {got[n:n+100]!r}, expected {expected[n:n+100]!r}")


def ordering_control(engine, work):
    """Exercise one real object-name divergence, keeping the oracle fixed."""
    source = work / "source-mutant"
    source.mkdir()
    for file in HERE.glob("*.vva"):
        text = file.read_text()
        if file.name == "tree.vva":
            needle = "let order = object::key(label, folder);"
            assert text.count(needle) == 1
            text = text.replace(needle, "let order = label.to_string();")
        (source / file.name).write_text(text)
    model = Model({})
    lines = ["add a/z 616263", "add a.b 00ff", "tree"]
    script = ("\n".join(lines)+"\n").encode()
    expected = "".join(model.command(line) for line in lines).encode()
    good = model.last
    # The control must change exactly the order of the two root entries.
    raw = model.store[good]
    assert raw[5:10] == b"Ba.b\0" and raw[50:53] == b"Ta\0"
    wrong = sha(frame(b"T", raw[50:] + raw[5:50]))
    assert good != wrong
    for folder, version in [(HERE, "original"), (source, "mutant")]:
        root = work / version
        root.mkdir()
        cmd = [COMPILER, "run", folder / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out", "--grant", f"files={root}"]
        got = subprocess.run(cmd, input=script, stdout=subprocess.PIPE, check=True,
                             timeout=60).stdout
        try:
            compare("tree order", got, expected)
        except AssertionError:
            if version == "original":
                raise
            compare("mutant", got, expected.replace(good.encode(), wrong.encode()))
            print(f"{engine} slash order {good}, rejected plain order {wrong}")
        else:
            if version == "mutant":
                raise AssertionError("tree ordering control escaped")


def check_pack(engine, root, model):
    path = root / "objects.cwp"
    data = path.read_bytes()
    compare("pack bytes", data, model.pack_bytes)
    contents = unpack(data)
    assert list(contents) == sorted(model.packed)
    print(f"verified {len(contents)} packed objects, {len(data)} bytes")
    for name, record in contents.items():
        compare(name, record, (root / name[:2] / name[2:]).read_bytes())
    first = min(contents)
    offset = int.from_bytes(data[48:52], "big")
    broken = bytearray(data)
    broken[offset] ^= 1
    cmd = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
           "--grant", "input", "--grant", "out", "--grant", f"files={root}"]
    try:
        # A loose copy still exists. Corruption must never select it.
        for edit, expected in [(broken, b"error identity 0\n"),
                               (data[:56] + bytes(4) + data[60:], b"error base 56\n"),
                               (data[:-1], f"error extent {52 * len(contents)}\n".encode())]:
            path.write_bytes(edit)
            got = subprocess.run(cmd, input=f"get {first}\n".encode(), check=True,
                                 stdout=subprocess.PIPE, timeout=60).stdout
            compare("damaged pack", got, expected)
    finally:
        path.write_bytes(data)


def parallel(engine, work, script, expected, store, sequential):
    assert script.splitlines().count(b"pack") == 1
    for direction in ("forward", "reverse"):
        root = work / direction
        root.mkdir()
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out", "--grant", f"files={root}",
               "--grant", "threads=2"]
        command = f"pack {direction}\n".encode()
        # Also join two empty lanes before admitting any objects.
        replay = command + script.replace(b"\npack\n", b"\n" + command)
        assert replay.splitlines().count(command.rstrip()) == 2
        got = subprocess.run(cmd, input=replay, stdout=subprocess.PIPE,
                             check=True, timeout=240).stdout
        compare(direction, got, b"pack 0 0 0\n" + expected)
        compare(direction, (root / "objects.cwp").read_bytes(), sequential)
        verify_folder(root, store)
        print(f"{engine} {direction} joined, {len(sequential)} bytes identical to sequential",
              flush=True)
    if engine == "native":
        import workers
        workers.run(work)


def main():
    if not __debug__:
        raise RuntimeError("enable Python assertions to run Commit Weave checks")
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    start = time.monotonic()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        work = Path(tmp)
        script, expected = digest_cases()
        other, oracle = objects() if args.through >= 2 else (b"", b"")
        root = work / "objects"
        store = {}
        if args.through >= 3:
            root.mkdir()
            more, records = loose_cases(store)
            other += more
            oracle += records
        model = Model(store)
        for n, name in enumerate(["trees", "refs", "history", "diff", "lines", "delta", "pack"], start=4):
            if args.through >= n:
                more, records = model.fixture(HERE / "fixtures" / f"{name}.txt")
                other += more
                oracle += records
        compare("rust", rust(work, other), oracle)
        script += other
        expected += oracle
        (work / "expected").write_bytes(expected)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        if args.through >= 3:
            cmd.extend(["--grant", f"files={root}"])
        else:
            cmd.extend(["--entry", "inspect"])
        got = subprocess.run(cmd, input=script, stdout=subprocess.PIPE, check=True,
                             timeout=240).stdout
        compare("trace", got, (work / "expected").read_bytes())
        if args.through >= 3:
            verify_folder(root, store)
        if args.through >= 10:
            check_pack(args.engine, root, model)
        if args.through >= 13:
            parallel(args.engine, work, other, oracle, store, (root / "objects.cwp").read_bytes())
        if args.through >= 4:
            ordering_control(args.engine, work)
        if args.through >= 12:
            import probes
            probes.run(args.engine, work)
        if args.through >= 11:
            import speed
            speed.run(args.engine, work)
            speed.reduction(args.engine)
        print(f"PASS {args.engine} through {args.through}, {len(got.splitlines())} lines, "
              f"{time.monotonic() - start:.3f}s")


if __name__ == "__main__":
    main()
