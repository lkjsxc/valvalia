"""Whole-string hunk oracles and recorded editor transactions."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from check import HERE, emit, encoded
from family import Family
from restart import script


def lines(raw):
    return [m[0] for m in re.finditer(rb"[^\r\n]*(?:\r\n|\r|\n|$)", raw) if m[0]]


def git_ranges(root, before, after):
    (root / "old").write_bytes(before)
    (root / "new").write_bytes(after)
    proc = subprocess.run(["git", "diff", "--no-index", "--no-color", "--no-ext-diff",
                           "-U0", "old", "new"], cwd=root, capture_output=True, timeout=10)
    assert proc.returncode in (0, 1), proc.stderr

    def interval(first, count):
        n = int(count or 1)
        start = int(first) - int(n != 0)
        return start, start + n

    return [(*interval(a, b), *interval(x, y)) for a, b, x, y in
            re.findall(rb"^@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@", proc.stdout, re.M)]


def describe(old, new, spans):
    a, b = lines(old), lines(new)
    left, right = a.copy(), b.copy()
    parts = []
    for i, j, x, y in spans:
        parts.append(f"{i} {j} {x} {y} {encoded(b''.join(a[i:j]))} {encoded(b''.join(b[x:y]))}")
    for i, j, x, y in reversed(spans):
        left[i:j], right[x:y] = b[x:y], a[i:j]
    assert b"".join(left) == new and b"".join(right) == old
    return "|".join(parts) or "-"


def hunk_checks(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        src, out = root / "source", root / "dest"
        src.mkdir()
        out.mkdir()
        cases = [
            (b"A\nB\nC\nD\nE\n", b"X\nB\nC\nD\nY\n", None),
            (b"A\r\nB\r\nC", b"alpha\r\nB\r\nC\r\n", None),
            (b"a\nb\nc\nd\n", b"b\ne\nc\nf", None),
            (b"r\nr\ns\n", b"r\ns\nr\n", [(1, 2, 1, 1), (3, 3, 2, 3)]),
            (b"a\rb\rc", b"x\rb\ry", [(0, 1, 0, 1), (2, 3, 2, 3)]),
            (b"", b"one", None), (b"one", b"", None), (b"", b"", None),
        ]
        for k, (old, new, spans) in enumerate(cases):
            if spans is None:
                spans = git_ranges(root, old, new)
            answer = describe(old, new, spans)
            (src / "a").write_bytes(old)
            base, fork = f"base{k}", f"fork{k}"
            suite.run(src, out, script(["workspace/1", "open a", f"persist {base}",
                      f"do 1 0 edit 0 {len(old)} {encoded(new)}", "do 1 1 undo",
                      "do 1 2 edit 0 0 x7a", f"persist {fork}"]),
                      ["ok 1", "ok 1", f"ok {len(new)}", "ok 0", f"ok {len(old)+1}", "ok 1"])
            suite.run(src, out, script(["workspace/1", f"resume {fork}", "do 1 3 undo",
                      "do 1 4 redo 1", "hunks 1 5 0", f"hunks 1 5 {base} 0",
                      f"preview 1 5 0 forward {len(spans)}", f"preview 1 5 0 back {len(spans)}",
                      "preview 1 5 0 forward 999", "do 1 5 export"]),
                      ["ok 1", "ok 0", "ok 1", "ok " + answer, "ok " + answer,
                       "ok " + encoded(new), "ok " + encoded(old), "err preview hunk 999",
                       "ok " + encoded(new)])
        scratch = root / "cover"
        scratch.mkdir()
        for file in HERE.glob("*.vva"):
            shutil.copy(file, scratch)
        path = scratch / "hunks.vva"
        source = path.read_text()
        stop = "if i < m && j < n && same(&old, &new, i, j) { break; }"
        assert source.count(stop) == 1
        # Continue through equal runs only when another difference follows.
        path.write_text(source.replace(stop, "if old.slice(i, m) == new.slice(j, n) { break; }"))
        mutant = emit(scratch)
        before, after, _ = cases[0]
        (src / "a").write_bytes(before)
        control = b"X\nB\nC\nD\nE\n"
        for changed in (control, after):
            cmd = script(["workspace/1", "open a", f"do 1 0 edit 0 10 {encoded(changed)}",
                          "hunks 1 1 0", "preview 1 1 0 forward 1"])
            oracle = ["ok 1", "ok 10", "ok " + describe(before, changed, git_ranges(root, before, changed)),
                      "ok " + encoded(control)]
            suite.run(src, out, cmd, oracle)
            if changed == control:
                suite.run(src, out, cmd, oracle, mutant)
                continue
            wrong = ["ok 1", "ok 10", "ok " + describe(before, changed, [(0, 5, 0, 5)]),
                     "ok " + encoded(after)]
            try:
                suite.run(src, out, cmd, oracle, mutant)
            except AssertionError as exc:
                assert exc.args == ((2, b"hunks 1 1 0", oracle[2], wrong[2]),), exc
            else:
                raise AssertionError("covering hunk survived")
            suite.run(src, out, cmd, wrong, mutant)
            print(suite.engine, "two hunks vs one, first-only", oracle[3], "vs", wrong[3])
        suite.run(HERE / "fixtures", out, (HERE / "review.txt").read_bytes(),
                  ["ok 1", "ok 10", "ok " + describe(before, after, [(0, 1, 0, 1), (4, 5, 4, 5)]),
                   "ok " + encoded(control), "ok " + encoded(before)])
        (src / "a").write_bytes(b"q\n" * 512)
        suite.run(src, out, script(["workspace/1", "open a", "hunks 1 0 0"]),
                  ["ok 1", "err hunks matrix 263169"])


def borrowed(suite, tree):
    from check import invoke
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        shutil.copy(HERE / "lookup.vva", root)
        main = root / "main.vva"
        twin = (HERE / "lookup.txt").read_text()
        main.write_text(twin)
        invoke("run", emit(root), "--engine", suite.engine)
        main.write_text(twin.replace("read(&a, local)", "read(&a, foreign)"))
        diagnostic = invoke("check", main, success=False)
        assert "main.vva:10:" in diagnostic and "E_BRAND foreign arena handle" in diagnostic, diagnostic
        print(suite.engine, diagnostic.splitlines()[0])
    f = Family(tree, {"a": "a\r\nkeep\nb\nmore\nlast", "b": "a\r\nkeep\nmore\nlast", "c": "scratch"})
    for name in "acb":
        f.open(name)
    a, target, b = f.docs.values()
    a.batch([(0, 0, "😀")])
    f.update(1)
    b.batch([(0, 1, "β"), (13, 17, "x\n終")])
    f.update(3)
    f.check("clip 2 0 2 0 3 1", "clip syntax 3", True)
    f.check("clip 2 0 1 1 3 0", "clip version 0", True)
    pairs = [("😀a\r\n", "β\r\n"), ("b\n", ""), ("last", "x\n終")]
    target.batch([(0, 7, "".join(q for p, q in pairs))])
    f.version[2] += 1
    answer = "|".join(f"{encoded(p.encode())} {encoded(q.encode())}" for p, q in pairs)
    f.check("clip 2 0 1 1 3 1", answer)
    target.travel()
    f.update(2)
    f.run(suite)


def subsets(suite, tree):
    f = Family(tree, {"a": "A\r\nB\nC\nD\nE"})
    f.open("a")
    doc = f.docs[1]
    doc.mark("whole", 0, "L", 10, "R")
    f.update(1)
    edits = [(0, 3, "α\n"), (5, 7, ""), (9, 10, "😀")]
    doc.batch(edits)
    f.update(1)
    f.check("stage 1 2 1 2 0", "stage base 1", True)
    doc.travel()
    f.update(1)
    for command, reason in [("1 2 1 2 0", "version 2"), ("1 3 1 7 1", "revision 7"),
                            ("1 3 1 2 1 1", "hunk 1"), ("1 3 1 2 2 0", "hunk 0"),
                            ("1 3 1 2 3", "hunk 3")]:
        f.check("stage " + command, "stage " + reason, True)
    for mask in range(8):
        indices = [i for i in range(3) if mask >> i & 1]
        cmd = f"stage {f.key(1)} 1 2" + "".join(f" {i}" for i in indices)
        doc.batch([edits[i] for i in indices])
        if mask:
            f.update(1, cmd)
            f.check(f"stage {f.key(1)} 1 2 0", "stage base 1", True)
            doc.travel()
            f.update(1)
        else:
            f.check(cmd, len(doc.text.encode()))
        f.check(f"do {f.key(1)} audit", len(doc.nodes))
    f.run(suite)


def merges(suite, tree):
    # A line key may be absent, deleted, blank, or an insertion before a row.
    # Each side edits isolated keys with unique unchanged separators.
    base = ["A\n", "B\n", "C\n", "D\n", "E\n"]
    cases = [
        ({0: "α\n"}, {4: "Y\n"}),
        ({2: ""}, {2: "\n"}),
        ({0: "X\n", 4: "Z\n"}, {0: "Y\n", 2: ""}),
        ({2: "X\n"}, {2: "X\n"}),
        ({1: "i\n"}, {1: "j\n"}),
        ({1: "i\n"}, {1: "i\n"}),
    ]
    for a, b in cases:
        f = Family(tree, {"a": "".join(base)})
        f.open("a")
        doc = f.docs[1]

        def edits(table):
            return [(2*i, 2*i if i == 1 else 2*i+2, text) for i, text in table.items()]

        for branch in (a, b):
            doc.batch(edits(branch))
            f.update(1)
            doc.travel()
            f.update(1)
        for choice in ("stop", "left", "right"):
            cmd = f"merge {f.key(1)} 0 1 2 {choice}"
            conflicts = [i for i in a.keys() & b.keys() if a[i] != b[i]]
            if choice == "stop" and conflicts:
                f.check(cmd, f"merge conflict {min(conflicts)}", True)
                continue
            merged = a | b if choice == "right" else b | a
            doc.batch(edits(merged))
            f.update(1, cmd)
            doc.travel()
            f.update(1)
        f.check(f"merge {f.key(1)} 0 1 2 both", "merge syntax 6", True)
        doc.travel(1)
        f.update(1)
        f.check(f"merge {f.key(1)} 1 1 2 left", "merge branch 2", True)
        f.run(suite)


def paired(suite, tree):
    for reverse in (False, True):
        f = Family(tree, {"a": "A\nB\nC\n", "b": "1\n2\n3\n"})
        for i, name in enumerate("ab", 1):
            f.open(name)
            doc = f.docs[i]
            doc.mark("range", 0, "L", 6, "R")
            f.update(i)
            doc.batch([(0, 2, "a\n"), (4, 6, "β\n")])
            f.update(i)
            doc.travel()
            f.update(i)
        groups = ["1 3 1 2 0", "2 3 1 2 1"]
        if reverse:
            groups.reverse()
        f.check(f"pair {groups[0]} {groups[1][:-1]}9", "pair hunk 9", True)
        f.check(f"pair {groups[0]} {groups[0]}", f"pair duplicate {groups[0][0]}", True)
        for i in (1, 2):
            f.check(f"do {f.key(i)} storage", "5 0 3 2 3")
        f.docs[1].batch([(0, 2, "a\n")])
        f.docs[2].batch([(4, 6, "β\n")])
        f.version.update({1: 4, 2: 4})
        f.check("pair " + " ".join(groups), 13)
        for i in (1, 2):
            f.docs[i].travel()
            f.update(i)
        for width in (1, 2):
            f.run(suite, width)


def patches(suite, tree):
    import os
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        env = dict(os.environ, LC_ALL="C", GIT_CEILING_DIRECTORIES=str(root))
        for number, (old, new) in enumerate([
            (b"A\nB\nC\nD\nE\nF\nG", b"X\nB\nC\nD\nE\nF\nY"),
            (b"one\r\ntwo\r\n", b"one\r\nmore\r\ntwo\r\n"),
            (b"no LF", b"no LF\n"), (b"\n", b""), (b"", "😀".encode()),
        ]):
            case = root / str(number)
            case.mkdir()
            src, target, out, work = [case / n for n in ("a", "b", "dest", "work")]
            for p in (src, target, out, work):
                p.mkdir()
            (src / "log").write_bytes(old)
            (target / "log").write_bytes(new)
            (work / "log").write_bytes(old)
            # Inspect the exact bytes written before checking the reported size.
            from check import invoke
            cmd = ["workspace/1", "open log", f"do 1 0 edit 0 {len(old)} {encoded(new)}", "patch 1 1 0 delta"]
            reply = invoke("run", suite.ir, "--engine", suite.engine, "--grant", f"source={src}",
                           "--grant", f"dest={out}", "--grant", "threads=1", "--grant", "input",
                           "--grant", "out", data=script(cmd))
            delta = (out / "delta").read_bytes()
            assert reply.splitlines() == ["ok 1", f"ok {len(new)}", f"ok {len(delta)}"], reply
            subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], input=delta, check=True,
                           timeout=10, env=env, cwd=work)
            assert (work / "log").read_bytes() == new
            result = subprocess.run(["git", "diff", "--no-index", "--no-prefix", "--no-color",
                                     "--no-ext-diff", "-U1", "a/log", "b/log"],
                                    capture_output=True, cwd=case, timeout=10, env=env)
            assert result.returncode == 1, result.stderr
            for name, payload in [("git", result.stdout), ("own", delta)]:
                (src / name).write_bytes(payload)
                suite.run(src, out, script(["workspace/1", "open log", f"import 1 0 {name}",
                          "do 1 1 export", "do 1 1 undo", "do 1 2 export"]),
                          ["ok 1", f"ok {len(new)}", "ok " + encoded(new), "ok 0", "ok " + encoded(old)])
            if number == 0:
                assert delta.count(b"@@ -") == 2 and delta.count(b"\\ No newline") == 2
                (src / "foreign").write_bytes(delta.replace(b"b/log", b"b/tmp"))
                (src / "stale").write_bytes(delta.replace(b" F\n", b" z\n"))
                (src / "suffix").write_bytes(b"--- a/log\n+++ b/log\n@@ -7,0 +8 @@\n+more\n")
                suite.run(src, out, script(["workspace/1", "open log", "import 1 0 foreign",
                          "import 1 0 stale", "import 1 0 suffix", "do 1 0 export", "do 1 0 storage"]),
                          ["ok 1", "err import path 0", "err import context 5", "err import patch 3",
                           "ok " + encoded(old), "ok 0 0 1 1 1"])


def budgets(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        src, out = root / "source", root / "dest"
        src.mkdir()
        out.mkdir()
        raw = b"a"*131070 + "😀".encode()
        (src / "a").write_bytes(raw)
        (src / "b").write_bytes(b"b"*65536)
        (src / "c").write_bytes(b"c")
        (src / "d").write_bytes(raw + b"x")
        suite.run(src, out, script(["workspace/1", "budget 262145 524288", "budget 262144 524289",
                  "budget 262144 524288", "budget 131074 196610", "open d", "open a", "open b",
                  "open c", "budget 2 2", "do 1 0 pos 131074", "do 1 0 at 0 131071",
                  "do 1 0 edit 0 0 x61", "do 1 0 edit 131070 131074 xf09fa689", "do 1 1 scanned",
                  "do 1 1 undo", "do 1 2 gc", "do 1 2 redo 1", "do 1 3 select 131070 131074",
                  "do 2 0 edit 0 0 x61"]),
                  ["err budget file 262145", "err budget live 524289", "ok 262144 524288",
                   "ok 131074 196610", "err open size 1", "ok 1", "ok 2", "err open aggregate 196611",
                   "err budget busy 2", "ok 0 131072", "err do position 131071", "err do size 131075",
                   "ok 131074", "ok 4", "ok 0", "ok 0 4 2", "ok 1", "ok xf09fa689",
                   "err do aggregate 65537"])
        suite.run(src, out, script(["workspace/1", "budget 2 3", "open c", "do 1 0 edit 0 0 x61",
                  "persist tiny"]), ["ok 2 3", "ok 1", "ok 2", "ok 1"])
        import struct
        assert (out / "tiny").read_bytes().startswith(b"PTB1" + struct.pack("<II", 2, 3))
        suite.run(src, out, script(["workspace/1", "resume tiny", "do 1 1 edit 0 0 x61", "do 1 1 undo",
                  "do 1 2 redo 1", "do 1 3 export"]), ["ok 1", "err do size 3", "ok 0", "ok 1", "ok x6163"])


def decode_generation(raw):
    import struct
    import zlib
    magic, serial, n = struct.unpack_from("<4sII", raw)
    assert magic == b"PTG1" and len(raw) == n+16
    assert zlib.adler32(raw[:-4]) == struct.unpack("<I", raw[-4:])[0]
    data, at = raw[12:-4], 4

    def word():
        nonlocal at
        at += 4
        return struct.unpack_from("<I", data, at-4)[0]

    def blob():
        nonlocal at
        size = word()
        at += size
        return data[at-size:at]

    assert data[:4] in (b"PTW1", b"PTB1")
    limits = (word(), word()) if data.startswith(b"PTB1") else (131072, 196608)
    next_id = word()
    docs = {}
    for _ in range(word()):
        key, version, name, originals = word(), word(), blob(), word()
        assert key < next_id and name not in docs
        chunks = [(word(), blob()) for _ in range(word())]
        assert 1 <= originals <= len(chunks)
        texts = []
        for _ in range(word()):
            root = bytearray()
            for _ in range(word()):
                source, start, end = word(), word(), word()
                part = chunks[source][1]
                assert start < end <= len(part)
                root.extend(part[start:end])
            assert len(root) <= limits[0]
            texts.append(bytes(root))
        nodes = []
        for _ in range(word()):
            parent = word()
            if parent:
                text = texts[word()]
                marks = [(blob(), word(), word()) for _ in range(word())]
                nodes.append((parent-1, text, marks))
            else:
                nodes.append(None)
        current = word()
        pins = [(blob(), word()) for _ in range(word())]
        docs[name] = (key, version, current, nodes, pins)
    assert at == len(data) and sum(len(v[3][v[2]][1]) for v in docs.values()) <= limits[1]
    return serial, docs


def loss_states(cut, prior, image):
    # Unsynced data can vanish. A synced private file still needs the
    # directory rename to become durable under its public name.
    synced = cut in ("file", "rename", "dir", "uncertain")
    renamed = cut in ("rename", "dir", "uncertain")
    durable = cut == "dir"
    result = set()
    for retain_data in (False, True):
        for retain_entry in (False, True):
            files = {"old": prior}
            if (synced or retain_data) and renamed and (durable or retain_entry):
                files["new"] = image
            result.add(max(decode_generation(value)[0] for value in files.values()))
    return result


def inject(suite, root):
    scratch = root / "injected"
    scratch.mkdir()
    for p in HERE.glob("*.vva"):
        shutil.copy(p, scratch)
    path = scratch / "generation.vva"
    code = path.read_text()
    for old, replacement in [
        ("next: &Session)", "next: &Session, cut: u8)"),
        ("publish(dest, &next)?", "publish(dest, &next, space.docs[0].history.text().byte(&space.docs[0].store, 0))?"),
        ("    if file.write_all", '''    if cut == 65 {
        file.write_all(&next.wire[..9]).unwrap();
        panic!("cut private");
    }
    if file.write_all'''),
        ("if file.sync().is_err()", "if cut == 69 || file.sync().is_err()"),
        ("    drop(file);", '    if cut == 66 { panic!("cut file"); }\n    drop(file);'),
        ("    if dest.sync().is_err()", '''    if cut == 67 { panic!("cut rename"); }
    if cut == 70 || dest.sync().is_err()'''),
        ('    Ok(())\n}\n\nimpl Session', '    if cut == 68 { panic!("cut dir"); }\n    Ok(())\n}\n\nimpl Session'),
    ]:
        assert code.count(old) == 1, old
        code = code.replace(old, replacement)
    path.write_text(code)
    return emit(scratch)


def generations(suite, tree):
    from check import invoke
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        src, base = root / "source", root / "base"
        src.mkdir()
        base.mkdir()
        (src / "a").write_bytes(b"abc")
        (src / "b").write_bytes(b"other")
        suite.run(src, base, script(["workspace/1", "open a", "open b", "do 1 0 mark range 0 L 3 R",
                  "do 2 0 pin keep", "checkpoint"]), ["ok 1", "ok 2", "ok 1", "ok 0", "ok 1"])
        first = (base / ".pt-odd").read_bytes()
        first_docs = {b"a": (1, 1, 1, [(0, b"abc", []), (0, b"abc", [(b"range", 0, 7)])], []),
                      b"b": (2, 1, 0, [(0, b"other", [])], [(b"keep", 0)])}
        assert decode_generation(first) == (1, first_docs)
        ir = inject(suite, root)
        for number, cut in enumerate(("private", "file", "rename", "dir", "sync", "uncertain"), 65):
            out = root / cut
            shutil.copytree(base, out)
            command = script(["workspace/1", "recover", f"do 1 1 edit 0 1 x{number:02x}", "checkpoint"])
            if cut in ("sync", "uncertain"):
                suite.run(src, out, command, ["ok 1", "ok 3", f"err checkpoint {cut} 2"], ir)
            else:
                msg = invoke("run", ir, "--engine", suite.engine, "--grant", "threads=1",
                             "--grant", f"source={src}", "--grant", f"dest={out}",
                             "--grant", "input", "--grant", "out", data=command, success=False)
                assert "generation.vva:" in msg and "cut " + cut in msg, msg
            assert (out / ".pt-odd").read_bytes() == first
            public, private = out / ".pt-even", out / ".pt-staging"
            renamed = cut in ("rename", "dir", "uncertain")
            assert public.exists() == renamed
            assert private.exists() == (cut in ("private", "file"))
            if cut == "private":
                assert len(private.read_bytes()) == 9
            data = bytes([number]) + b"bc"
            image = public.read_bytes() if renamed else private.read_bytes() if private.exists() else b""
            if renamed or cut == "file":
                expected = first_docs.copy()
                expected[b"a"] = (1, 2, 2, first_docs[b"a"][3]+[(1, data, [(b"range", 0, 7)])], [])
                assert decode_generation(image) == (2, expected)
            allowed = {2} if cut == "dir" else {1, 2} if renamed else {1}
            assert loss_states(cut, first, image) == allowed
            version = 2 if renamed else 1
            suite.run(src, out, script(["workspace/1", "recover", f"do 1 {version} export", "do 2 1 export"]),
                      [f"ok {version}", "ok " + encoded(data if renamed else b"abc"), "ok x6f74686572"])
            if renamed:
                broken = image.replace(b"other", b"Other")
                assert broken != image
                public.write_bytes(broken)
                suite.run(src, out, script(["workspace/1", "recover", "do 1 1 export", "do 2 1 export"]),
                          ["ok 1", "ok x616263", "ok x6f74686572"])
        print(suite.engine, "four process cuts, two sync errors, six modeled loss boundaries")


def writers(suite, tree):
    import contextlib
    import fcntl
    import os
    import select
    import signal
    import time
    import zlib
    from check import COMPILER

    @contextlib.contextmanager
    def editor():
        args = [COMPILER, "run", suite.ir, "--engine", suite.engine, "--entry", "live",
                "--grant", f"source={src}", "--grant", f"dest={dest}",
                "--grant", "input", "--grant", "out", "--grant", "threads=1"]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              bufsize=0, start_new_session=True) as proc:
            def send(cmd, expected):
                data = (cmd + "\n").encode()
                assert proc.stdin.write(data) == len(data)
                reply = b""
                stop = time.monotonic() + 90
                while not reply.endswith(b"\n"):
                    assert select.select([proc.stdout], [], [], max(0, stop-time.monotonic()))[0], cmd
                    chunk = proc.stdout.read(4096)
                    assert chunk and len(reply) < 1024, (cmd, reply, proc.poll())
                    reply += chunk
                assert reply == (expected + "\n").encode(), (cmd, expected, reply)
                suite.rows += 1

            try:
                yield send
                proc.stdin.close()
                assert proc.wait(timeout=30) == 0 and not proc.stdout.read()
                suite.runs += 1
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=10)

    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, dest = Path(folder) / "source", Path(folder) / "dest"
        src.mkdir()
        dest.mkdir()
        raw = b"A\nB\nC"
        (src / "a").write_bytes(raw)
        suite.run(src, dest, script(["workspace/1", "open a", "checkpoint"]), ["ok 1", "ok 1"])
        lock = dest / ".pt-lock"
        odd = dest / ".pt-odd"
        with editor() as one, editor() as two:
            one("recover", "ok 1")
            two("recover", "ok 1")
            one("do 1 0 edit 0 1 x580a57", "ok 7")
            two("do 1 0 edit 4 5 x59", "ok 5")
            with lock.open("ab") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                one("checkpoint", "err checkpoint lock 11")
            (dest / ".pt-staging").write_bytes(b"orphan")
            one("checkpoint", "ok 2")
            two("checkpoint", "err checkpoint stale 2")
            two("do 1 1 export", "ok " + encoded(b"A\nB\nY"))
            two("rebase 1 1", "ok 2")
            two("do 1 2 export", "ok " + encoded(b"X\nW\nB\nY"))
            two("checkpoint", "ok 3")
        first, docs = decode_generation(odd.read_bytes())
        assert first == 3 and docs[b"a"][3][-1][1] == b"X\nW\nB\nY"
        with editor() as one, editor() as two:
            for send in one, two:
                send("recover", "ok 3")
            one("do 1 2 edit 0 1 x50", "ok 7")
            two("do 1 2 edit 0 1 x51", "ok 7")
            one("checkpoint", "ok 4")
            two("rebase 1 3", "err rebase conflict 0")
            two("do 1 3 export", "ok " + encoded(b"Q\nW\nB\nY"))
            two("checkpoint", "err checkpoint stale 4")
        with editor() as one:
            one("recover", "ok 4")
            even = dest / ".pt-even"
            wire = even.read_bytes()
            altered = wire[:-4].replace(raw, b"Z\nB\nC")
            assert altered != wire[:-4]
            with lock.open("ab") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                even.write_bytes(altered + zlib.adler32(altered).to_bytes(4, "little"))
            one("checkpoint", "err checkpoint stale 4")
        suite.run(src, dest, script(["workspace/1", "recover", "do 1 3 export", "do 1 3 undo",
                  "do 1 4 export"]), ["ok 4", "ok " + encoded(b"P\nW\nB\nY"), "ok 2",
                  "ok " + encoded(b"X\nW\nB\nY")])
        print(suite.engine, "writer barriers, flock contention, stale bytes, disjoint rebase and conflict")


def search(suite, tree):
    from peer import pinned, REV
    from check import invoke

    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        peer = pinned(root)
        src, out = root / "src", root / "out"
        src.mkdir()
        out.mkdir()
        f = Family(tree, {"a": "K1\r\na\nK2", "b": "K3\nb\nK4\n"})
        for i, name in enumerate("ab", 1):
            (src / name).write_bytes(f.files[name].encode())
            f.open(name)
            f.docs[i].mark("m", 0, "L", 2, "R")
            f.update(i)

        def query(i, tag):
            raw = f.docs[i].text.encode()
            request = b"find\nK[0-9]\n" + raw
            # Run the same frozen prefix up to this query, including all
            # failures on refresh. Each request gets a distinct public name.
            cmd = f"find {f.key(i)} {encoded(b'K[0-9]')} q{tag}"
            suite.run(src, out, script(f.commands+[cmd]), f.expected+[f"ok {len(request)}"])
            wire = (out / f"q{tag}").read_bytes()
            assert wire == request
            records = invoke("run", peer, "--engine", suite.engine, "--grant", "input",
                             "--grant", "out", "--grant", "threads=1", data=wire).encode()
            expected = []
            edits = []
            for hit in re.finditer(rb"K[0-9]", raw):
                line = raw[:hit.start()].count(b"\n")+1
                edits.append((*hit.span(), "雪"))
                expected += [f"S:{line}", f"M:{line}:{hit.start()}:{hit.end()}:{hit[0].decode()}"]
            assert len(edits) == 2 and records == script(expected + ["C:2"])
            (src / f"q{tag}").write_bytes(wire)
            (src / f"r{tag}").write_bytes(records)
            return edits

        edits = {1: query(1, "a"), 2: query(2, "b")}
        f.docs[2].batch([(3, 4, "bb")])
        f.update(2)
        prefix = "matches2 xe99baa 1 1 qa ra 2 "
        f.check(prefix + "1 qb rb", "matches2 version 1", True)
        f.check(prefix + "2 qb rb", "matches2 frozen 2", True)
        edits[2] = query(2, "c")
        f.check(prefix + "2 qc rb", "matches2 record 4", True)
        before = {i: doc.text.encode() for i, doc in f.docs.items()}
        for i in (1, 2):
            f.docs[i].batch(edits[i])
            f.version[i] += 1
        after = {i: doc.text.encode() for i, doc in f.docs.items()}
        f.check(prefix + "2 qc rc", sum(map(len, after.values())))
        for i in (1, 2):
            f.check(f"do {f.key(i)} save file{i}", len(after[i]))
            f.docs[i].travel()
            f.update(i)
            ranges = [(0, 1, 0, 1), (2, 3, 2, 3)]
            f.check(f"hunks {f.key(i)} {i+1}", describe(after[i], before[i], ranges))
        suite.run(src, out, script(f.commands), f.expected)
        for i in (1, 2):
            assert (out / f"file{i}").read_bytes() == after[i]
        print(suite.engine, REV, "two files, three peer calls, stale second input, atomic refresh and undo")


def resume_review(suite, tree):
    import struct
    import zlib
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, dest = Path(folder) / "src", Path(folder) / "dest"
        src.mkdir()
        dest.mkdir()
        before, after = b"A\nB\nC", b"X\nB\nY"
        (src / "a").write_bytes(b"A\nB\n!")
        prefix = ["workspace/1", "open a", "do 1 0 edit 4 5 x43", "do 1 1 edit 0 1 x51", "do 1 2 undo",
                  "do 1 3 prune 2", "do 1 4 edit 0 5 " + encoded(after), "do 1 5 undo"]
        replies = ["ok 1", "ok 5", "ok 5", "ok 1", "ok 1", "ok 5", "ok 1"]
        suite.run(src, dest, script(prefix + ["pause 1 6 3 refused 1 0", "pause 1 6 3 review 1",
                  "do 1 6 compact", "do 1 6 gc", "persist work"]),
                  replies + ["err pause hunk 0", "ok 1", "ok 1", "ok 2 5 3", "ok 1"])
        assert not (dest / "refused").exists()
        wire = (dest / "review").read_bytes()
        data = b"PTR1" + struct.pack("<6I", 1, 6, 1, 3, 1, 1)
        for part in (b"a", before, after):
            data += struct.pack("<I", len(part)) + part
        assert wire == data + struct.pack("<I", zlib.adler32(data))
        changed = data.replace(after, b"Z\nB\nY")
        (dest / "bad").write_bytes(changed + wire[-4:])
        (dest / "foreign").write_bytes(changed + struct.pack("<I", zlib.adler32(changed)))
        suite.run(src, dest, script(["workspace/1", "resume work", "continue 1 6 bad", "continue 1 6 foreign",
                  "continue 1 6 review", "do 1 7 export", "do 1 7 undo", "continue 1 8 review",
                  "do 1 8 export", "do 1 8 redo 3", "do 1 9 export"]),
                  ["ok 1", "err continue ticket 0", "err continue ticket 24", "ok 5",
                   "ok " + encoded(b"A\nB\nY"), "ok 1", "err continue ticket 4",
                   "ok " + encoded(before), "ok 3", "ok " + encoded(after)])


def workspace_edits(suite, tree):
    import copy
    import json
    from check import positions

    def edit(line, start, end, text):
        return {"range": {"start": {"line": line, "character": start},
                          "end": {"line": line, "character": end}}, "newText": text}

    def event(name, edits):
        return {"textDocument": {"uri": "file:///" + name, "version": 1}, "edits": edits}

    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, out = Path(folder) / "inputs", Path(folder) / "out"
        src.mkdir()
        out.mkdir()
        f = Family(tree, {"a": "Q😀R\r\n雪!", "b": "😀beta\nend"})
        for i, name in enumerate("ab", 1):
            (src / name).write_text(f.files[name])
            f.open(name)
            f.docs[i].mark("all", 0, "L", len(f.files[name].encode()), "R")
            f.update(i)
        events = [event("a", [edit(1, 1, 2, "😀"), edit(0, 0, 1, "big"), edit(0, 3, 4, "R!<")]),
                  event("b", [edit(0, 0, 2, "x"), edit(0, 2, 6, "🪐")])]
        for kind, fault in [("version", "version 0"), ("unknown", "uri 1"),
                            ("duplicate", "duplicate 1"), ("surrogate", "position 1"),
                            ("overlap", "overlap 4"), ("extra", None)]:
            bad = copy.deepcopy(events)
            second = bad[1]
            if kind == "version":
                second["textDocument"]["version"] = 0
            elif kind == "unknown":
                second["textDocument"]["uri"] = "file:///c"
            elif kind == "duplicate":
                bad[1] = bad[0]
            elif kind == "surrogate":
                second["edits"] = [edit(0, 1, 2, "x")]
            elif kind == "overlap":
                second["edits"] = [edit(0, 0, 4, "X"), edit(0, 2, 6, "Y")]
            data = json.dumps({"documentChanges": bad}).encode()
            if kind == "extra":
                fault = f"json {len(data)}"
                data += b"{}"
            (src / kind).write_bytes(data)
            f.check("lsp " + kind, "lsp " + fault, True)
        wire = json.dumps({"documentChanges": events}, indent=1).encode()
        (src / "valid").write_bytes(wire)
        for i, row in enumerate(json.loads(wire)["documentChanges"], 1):
            doc = f.docs[i]
            table = {value: key for key, value in positions(doc.text).items()}
            batch = []
            for item in row["edits"]:
                points = [item["range"][k] for k in ("start", "end")]
                a, b = [table[p["line"], p["character"]] for p in points]
                batch.append((a, b, item["newText"]))
            doc.batch(sorted(batch))
            f.version[i] += 1
        assert f.docs[1].text == "big😀R!<\r\n雪😀" and f.docs[2].text == "x🪐\nend"
        f.check("lsp valid", sum(len(doc.text.encode()) for doc in f.docs.values()))
        f.check("lsp valid", "lsp version 1", True)
        for i in (2, 1):
            f.docs[i].travel()
            f.update(i)
        suite.run(src, out, script(f.commands), f.expected)


def offer(suite, tree):
    import json
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, out = Path(folder) / "source", Path(folder) / "dest"
        src.mkdir()
        out.mkdir()
        before = ["A\r\nB\n😀", "hi!\n"]
        first = '"\\\0\nX\n'
        after = [first + "B\nY", ""]
        prefix, answers = ["workspace/1"], []
        for i, name in enumerate("ab", 1):
            old = before[i-1].encode()
            new = after[i-1].encode()
            (src / name).write_bytes(old)
            prefix += [f"open {name}", f"do {i} 0 edit 0 {len(old)} {encoded(new)}", f"do {i} 1 undo"]
            answers += [f"ok {i}", f"ok {len(new)}", "ok 0"]
        suite.run(src, out, script(prefix + ["offer fail 1 2 1 2 0 1", "offer same 1 2 0",
                  "offer twice 1 2 1 1 2 1", "offer edit.json 2 2 1 1 2 1"]),
                  answers + ["err offer version 0", "err offer count 0", "err offer duplicate 1", "ok 2"])
        assert [p.name for p in out.iterdir()] == ["edit.json"]
        wire = (out / "edit.json").read_bytes()
        decoded = json.loads(wire)
        assert list(decoded) == ["documentChanges"]
        rows = decoded["documentChanges"]
        assert [row["textDocument"] for row in rows] == [
            {"uri": "file:///b", "version": 2}, {"uri": "file:///a", "version": 2}]

        def values(row):
            return [(r["range"]["start"]["line"], r["range"]["start"]["character"],
                     r["range"]["end"]["line"], r["range"]["end"]["character"], r["newText"])
                    for r in row["edits"]]

        assert values(rows[0]) == [(0, 0, 1, 0, "")]
        assert values(rows[1]) == [(0, 0, 1, 0, first), (2, 0, 2, 2, "Y")]
        (src / "edit.json").write_bytes(wire)
        suite.run(src, out, script(prefix + ["lsp edit.json", "lsp edit.json", "do 1 3 export",
                  "do 2 3 export", "do 1 3 undo", "do 2 3 undo", "do 1 4 export", "do 2 4 export"]),
                  answers + [f"ok {len(after[0].encode())}", "err lsp version 2",
                  "ok " + encoded(after[0].encode()), "ok x", "ok 0", "ok 0",
                  "ok " + encoded(before[0].encode()), "ok " + encoded(before[1].encode())])
        for count in (64, 65):
            base = b"A\nB\n" * count
            (src / "many").write_bytes(base)
            name = f"boundary{count}"
            suite.run(src, out, script(["workspace/1", "open many",
                      f"do 1 0 edit 0 {len(base)} {encoded(base.replace(b'A', b'Y'))}",
                      "do 1 1 undo", f"offer {name} 1 2 1"]),
                      ["ok 1", f"ok {len(base)}", "ok 0", "ok 1" if count == 64 else "err offer count 65"])
            assert (out / name).exists() == (count == 64)
            if count == 64:
                assert len(json.loads((out / name).read_bytes())["documentChanges"][0]["edits"]) == 64


def bounded_plans(suite, tree):
    f = Family(tree, {name: "a" for name in "abcd"})
    for name in f.files:
        f.open(name)
    # If the second or fifth repeated key reached the range parser,
    # the missing count would give a syntax error instead.
    groups = [f"{i} 0 1 0 0 0 1" for i in (4, 3, 2, 1)]
    wrap = "wrap x5b x5d " + " ".join(groups)
    f.check(wrap + " 3 0", "wrap duplicate 3", True)
    f.check("multi " + groups[0] + " x41 4 0", "multi duplicate 4", True)
    f.check("wrap x5b x5d " + " ".join([groups[0]]*128) + " invalid", "wrap duplicate 4", True)
    for i, doc in f.docs.items():
        f.check(f"do {i} 0 storage", "0 0 1 1 1")
    for i, doc in f.docs.items():
        doc.batch([(0, 1, "[a]")])
        f.version[i] += 1
    f.check(wrap, 12)
    for i in (1, 2, 3, 4):
        f.docs[i].travel()
        f.update(i)
    f.run(suite)
