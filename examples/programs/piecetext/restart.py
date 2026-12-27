"""Independent history oracle, storage corruption cases and publication cuts."""
from pathlib import Path
import shutil
import struct
import tempfile

from family import Family
from check import HERE, emit, invoke


def script(lines):
    return ("\n".join(lines) + "\n").encode()


def reopen(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        source, dest = root / "inputs", root / "out"
        source.mkdir()
        dest.mkdir()
        f = Family(tree, {"a": "abc😀\r\n", "b": "XY", "c": "retired"})
        for name in f.files:
            (source / name).write_bytes(f.files[name].encode())
            f.open(name)
        f.close(3)
        a, b = f.docs.values()
        a.mark("sel", 7, "R", 1, "L")
        f.update(1)
        f.copy(1, 0, 1, (2, 0, 2))
        f.version[1] += 1
        f.check("do 1 2 pin fork", 2)
        a.travel()
        f.update(1)
        f.copy(1, 1, 2, (2, 1, 2))
        f.copy(2, 0, 1, (1, 3, 7))
        f.check("persist state", 2)
        suite.run(source, dest, script(f.commands), f.expected)
        saved = (dest / "state").read_bytes()
        assert saved[:12] == b"PTW1" + struct.pack("<II", 4, 2)
        assert (dest / "state").stat().st_mode & 0o077 == 0
        assert not (dest / ".piece-pending").exists()
        (source / "a").write_bytes(b"changed on disk")
        f.commands, f.expected = ["workspace/1"], []
        f.check("resume state", 2)
        f.check("resume state", "resume busy 2", True)
        f.check("persist state", "persist create 17", True)
        a.travel()
        f.update(1)
        a.travel(2)
        f.update(1)
        b.travel()
        f.update(2)
        a.travel()
        f.update(1)
        a.travel(2)
        f.update(1, "do 1 8 goto fork")
        a.travel()
        f.update(1)
        f.open("c")
        f.check("do 1 10 save restored", len(a.text.encode()))
        suite.run(source, dest, script(f.commands), f.expected)
        assert (dest / "restored").read_bytes() == a.text.encode()
        assert (dest / "state").read_bytes() == saved
        for i, (blob, offset) in enumerate([(b"PTW2" + saved[4:], 0), (saved[:11], 8),
                                            (saved + b"x", len(saved)), (saved[:-4], len(saved)-4)]):
            (dest / f"broken{i}").write_bytes(blob)
            suite.run(source, dest, script(["workspace/1", f"resume broken{i}", "family"]),
                      [f"err resume archive {offset}", "ok -"])
        # Exercise arena holes and a later live ID through persistence.
        suite.run(source, dest, script(["workspace/1", "open b", "do 1 0 edit 0 1 x41",
                  "do 1 1 undo", "do 1 2 prune 1", "do 1 3 gc", "do 1 3 edit 0 1 x42",
                  "persist holes"]), ["ok 1", "ok 2", "ok 0", "ok 1", "ok 1 0 1", "ok 2", "ok 1"])
        suite.run(source, dest, script(["workspace/1", "resume holes", "family", "do 1 4 undo",
                  "do 1 5 redo 1", "do 1 5 redo 2", "do 1 6 audit"]),
                  ["ok 1", "ok 1 4 2 0,-,0 - x4259", "ok 0", "err do child 1", "ok 2", "ok 2"])
        # The mode selector is not a legal basename. A file with the
        # former space-delimited spelling still opens in ordinary mode.
        (source / "workspace 1").write_bytes(b"old")
        long_name = "a" * 255
        suite.run(source, dest, f"workspace 1\nexport\nsave .piece-pending\nsave {long_name}\n".encode(),
                  ["ok x6f6c64", "err save name 1", "ok 3"])
        assert (dest / long_name).read_bytes() == b"old"
        check_format(suite, source, dest)
        cuts(suite, root, source, dest)
        demo(suite, root)


def cuts(suite, root, source, dest):
    scratch = root / "inject"
    scratch.mkdir()
    for p in HERE.glob("*.vva"):
        shutil.copy(p, scratch)
    files = scratch / "files.vva"
    code = files.read_text()
    sync = "if dest.sync().is_err()"
    assert code.count(sync) == 1
    code = code.replace("    let written = bytes.len();", """    let written = bytes.len();
    if name == "before" || name == "before-state" {
        file.write_all(&bytes[..1]).unwrap();
        panic!("before publication");
    }""")
    code = code.replace(sync, """if name == "after" || name == "after-state" { panic!("after publication"); }
    let synced = if name == "uncertain" { Err(5i64) } else { dest.sync() };
    if synced.is_err()""")
    files.write_text(code)
    ir = emit(scratch)
    for cut in ["before", "after", "before-state", "after-state"]:
        data = (f"workspace/1\nopen b\npersist {cut}\n" if cut.endswith("state")
                else f"a\nsave {cut}\n").encode()
        report = invoke("run", ir, "--engine", suite.engine, "--grant", "threads=1",
                        "--grant", f"source={source}", "--grant", f"dest={dest}",
                        "--grant", "input", "--grant", "out", data=data,
                        success=False)
        assert "files.vva:" in report and cut.split("-")[0] + " publication" in report, report
        if cut.startswith("before"):
            (dest / ".piece-pending").rename(dest / (".interrupted-" + cut))
    assert not (dest / "before-state").exists()
    assert (dest / ".interrupted-before-state").read_bytes() == b"P"
    suite.run(source, dest, b"workspace/1\nresume after-state\nfamily\n",
              ["ok 1", "ok 1 0 0 0 - x5859"])
    assert not (dest / "before").exists()
    assert (dest / ".interrupted-before").read_bytes() == b"c"
    assert (dest / "after").read_bytes() == b"changed on disk"
    assert not (dest / ".piece-pending").exists()
    suite.run(source, dest, b"a\nsave uncertain\n", ["err save uncertain 15"], ir)
    assert (dest / "uncertain").read_bytes() == b"changed on disk"
    print(suite.engine, "private write interrupted, renamed file complete, directory sync uncertain")


def check_format(suite, source, dest):
    def fields(*values):
        return struct.pack("<" + "I" * len(values), *values)
    # Exact single-file encoding, constructed without the valvalia codec.
    head = b"PTW1" + fields(2, 1, 1, 0, 1) + b"b" + fields(1, 1, 0, 2) + b"XY"
    spans = fields(1, 1, 0, 0, 2)
    nodes = fields(1, 1, 0, 0, 0, 0)
    suite.run(source, dest, b"workspace/1\nopen b\npersist simple\n", ["ok 1", "ok 1"])
    assert (dest / "simple").read_bytes() == head + spans + nodes
    for name, raw, at in [
        ("extent", head + fields(1, 1, 0, 0, 3) + nodes, len(head)+16),
        ("parent", head + spans + fields(1, 2, 0, 0, 0, 0), len(head)+24),
        ("dead", head + spans + fields(1, 0, 0, 0), len(head)+28),
    ]:
        (dest / name).write_bytes(raw)
        suite.run(source, dest, f"workspace/1\nresume {name}\nfamily\n".encode(),
                  [f"err resume archive {at}", "ok -"])


def demo(suite, root):
    out = root / "demo"
    out.mkdir()
    suite.run(HERE / "fixtures", out, (HERE / "restart.txt").read_bytes(),
              ["ok 1", "ok 2", "ok 1", "ok 21", "ok 2", "ok 1", "ok 17",
               f"ok {(HERE / 'fixtures/hello.vva').stat().st_size - 3}", "ok 2"])
    suite.run(HERE / "fixtures", out, (HERE / "resume.txt").read_bytes(),
              ["ok 2", "ok 1", "ok 2", "ok 0 0 0 5 x48656c6c6f", "ok 0", "ok x48656c6c6f"])


def line_patch(before, after):
    import re
    # Independently split whole strings, including a final partial line.
    def rows(text):
        return [m[0] for m in re.finditer(r"[^\r\n]*(?:\r\n|\r|\n|$)", text) if m[0]]
    left, right = rows(before), rows(after)
    if left == right:
        return "-"
    lo, a, b = 0, len(left), len(right)
    while lo < min(a, b) and left[lo] == right[lo]:
        lo += 1
    while min(a, b) > lo and left[a-1] == right[b-1]:
        a -= 1
        b -= 1
    payload = "".join(right[lo:b])
    assert "".join(left[:lo]) + payload + "".join(left[a:]) == after
    return f"{lo} {a-lo} {b-lo} x{payload.encode().hex()}"


def diff(suite, tree):
    from check import positions
    import random
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        source, dest = root / "source", root / "dest"
        source.mkdir()
        dest.mkdir()
        base = "x\r\n😀\nz\rtail"
        files = {"base": base, "empty": "", "final": "abc\n"}
        for key, text in files.items():
            (source / key).write_bytes(text.encode())
        create = ["workspace/1", "open base", "open empty", "open final", "persist saved"]
        suite.run(source, dest, script(create), ["ok 1", "ok 2", "ok 3", "ok 3"])
        commands = ["workspace/1", "resume saved", "diff 1 0 saved 1", "diff 1 0 saved 0"]
        expected = ["ok 3", "err diff version 1", "ok -"]
        rng = random.Random(422030)
        for i, initial in enumerate(files.values(), 1):
            d = tree(initial)
            for step in range(12):
                offsets = list(positions(d.text))
                a, b = sorted(rng.choices(offsets, k=2))
                text = rng.choice(["", "\r", "\n", "\r\n", "🌲", "u", "界\r\n"])
                if step == 0 and i == 1:
                    a, b, text = 3, 7, "😁"
                if step == 0 and i == 3:
                    a, b, text = 3, 4, ""
                if step == 10:
                    a, b, text = 0, offsets[-1], initial
                d.batch([(a, b, text)])
                commands.extend([f"do {i} {step} {d.commands[-1]}", f"diff {i} {step+1} saved 0",
                                 f"delta {i} {step+1} 0", f"do {i} {step+1} export"])
                expected.extend([d.expected[-1], "ok " + line_patch(initial, d.text),
                                 "ok " + line_patch(initial, d.text), "ok x" + d.text.encode().hex()])
        suite.run(source, dest, script(commands), expected)

        # Two independent stores can assign identical numbers to unequal
        # bytes. Replacing the on-disk file keeps its length and slot.
        changed = base.replace("😀", "😁")
        (source / "base").write_bytes(changed.encode())
        patch = "ok " + line_patch(base, changed)
        suite.run(source, dest, script(["workspace/1", "open base", "diff 1 0 saved 0",
                  "do 1 0 edit 0 1 x59", "do 1 1 undo", "do 1 2 prune 1",
                  "delta 1 3 1", "do 1 3 gc", "diff 1 3 saved 0", "delta 1 3 0"]),
                  ["ok 1", patch, f"ok {len(changed.encode())}", "ok 0", "ok 1",
                   "err delta revision 1", "ok 1 0 1", patch, "ok -"])
        suite.run(source, dest, script(["workspace/1", "open empty", "diff 1 0 saved 0"]),
                  ["ok 1", "err diff identity 1"])
