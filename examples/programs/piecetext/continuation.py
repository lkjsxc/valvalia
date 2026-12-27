"""Checks for the continuation of Piece Text."""
from pathlib import Path
import tempfile
from check import HERE, emit, encoded
from family import Family
from review import describe, git_ranges
from restart import script


def sparse(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as temp:
        root = Path(temp)
        rows = [f"{i}\n".encode() for i in range(650)]
        for old, new, spans in [
            (b"a\nb\na\n", b"a\na\nb\n", [(1, 2, 1, 1), (3, 3, 2, 3)]),
            (b"z\n" * 8, b"", [(0, 8, 0, 0)]),
            (b"z\n" * 9, b"", None),
            (b"".join(rows), b"X\n" + b"".join(rows[1:-1]) + b"Y\n", "git"),
        ]:
            f = Family(tree, {"a": old.decode()})
            f.open("a")
            f.docs[1].batch([(0, len(old), new.decode())])
            f.update(1)
            if spans is None:
                f.check("sparse 1 1 0", "sparse distance 9", True)
            else:
                if spans == "git":
                    spans = git_ranges(root, old, new)
                else:
                    f.check("hunks 1 1 0", describe(old, new, spans))
                f.check("sparse 1 1 0", describe(old, new, spans))
            f.run(suite)
        (root / "a").write_bytes(b"\n" * 14000)
        out = root / "out"
        out.mkdir()
        suite.run(root, out, script(["workspace/1", "open a", "sparse 1 0 0"]),
                  ["ok 1", "err sparse band 266019"])


def budget(suite, tree):
    import shutil
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        for path in HERE.glob("*.vva"):
            shutil.copy(path, root)
        path = root / "multi.vva"
        source = path.read_text()
        assert source.count("total += count;") == 1
        path.write_text(source.replace("total += count;", "if seen.len() == 1 { total += count; }"))
        wrong = emit(root)
        for wrap in (False, True):
            op = "wrap" if wrap else "multi"
            for count in (32, 33):
                f = Family(tree, {"a": "a"*32, "b": "b"*count})
                f.open("a")
                f.open("b")
                cmd = "wrap x28 x29" if wrap else "multi"
                for i, size in [(1, 32), (2, count)]:
                    cmd += f" {i} 0 {size}"
                    for j in range(size):
                        cmd += f" 0 {j} 0 {j+1}" + ("" if wrap else " x7a")
                total = (32 + count) * (3 if wrap else 1)
                if count == 33:
                    f.check(cmd, f"{op} ranges 65", True)
                    f.run(suite)
                    try:
                        f.run(suite, ir=wrong)
                    except AssertionError as exc:
                        assert exc.args == ((4, cmd.encode()[:100], f"err {op} ranges 65", f"ok {total}"),), exc
                    else:
                        raise AssertionError("second head uncharged")
                    f.commands = f.commands[:-2]
                    f.expected = f.expected[:-2]
                for i, doc in f.docs.items():
                    doc.batch([(j, j+1, f"({c})" if wrap else "z") for j, c in enumerate(doc.text)])
                    f.version[i] += 1
                f.check(cmd, total)
                for i, doc in f.docs.items():
                    doc.travel()
                    f.update(i)
                if count == 32:
                    f.run(suite)
                f.run(suite, ir=wrong)
                print(op, count+32, "both heads checked")


def projection(suite, tree):
    f = Family(tree, {"a": "a\nkeep\nb", "b": "x\nkeep\ny", "c": ""})
    for name in "abc":
        f.open(name)
    f.docs[2].batch([(0, 0, "😀"), (7, 7, "終")])
    f.update(2)
    f.docs[3].batch([(0, 0, "😀x\n終y")])
    f.version[3] += 1
    f.check("clip 3 0 1 0 2 1", "x610a xf09f9880780a|x62 xe7b58279")
    f.docs[3].travel()
    f.update(3)
    f.run(suite)


def shared(suite, tree):
    import re
    import shutil
    import subprocess
    from check import invoke
    pin = "a67a792b5e8cd623a29c1bf0458aae39fd8f7ab5"
    prefix = "examples/programs/spangrep"
    with tempfile.TemporaryDirectory(dir=suite.root) as temp:
        archive = subprocess.check_output(["git", "archive", pin, prefix, "LICENSE", "NOTICE"], timeout=20)
        subprocess.run(["tar", "-xC", temp], input=archive, timeout=20, check=True)
        peer = Path(temp) / prefix
        shutil.copy(HERE / "ordered.vva", peer)
        shutil.copy(HERE / "adapter.txt", peer / "adapter.vva")
        assert (HERE / "ordered.vva").read_bytes() == (peer / "ordered.vva").read_bytes()
        answer = invoke("run", emit(peer, "adapter.vva"), "--engine", suite.engine, "--grant", "out")
        rows = sorted([(m.start(), len(m[0])) for m in re.finditer(b"ab", b"abab ab")] + [(2, 0)])
        assert answer == "".join(f"{a} {b}\n" for a, b in rows) + "overlap 1\n", answer
    f = Family(tree, {"a": "A\nB\nC\n"})
    f.open("a")
    doc = f.docs[1]
    edits = [(0, 0, "q\n"), (4, 6, "z\n")]
    doc.batch(edits)
    f.update(1)
    doc.travel()
    f.update(1)
    doc.batch(edits)
    f.update(1, "stage 1 2 0 1 0 1")
    f.run(suite)


def resolvers(suite, tree):
    f = Family(tree, {"a": "base", "b": "base"})
    for i, name in enumerate("ab", 1):
        f.open(name)
        pick = ["left", "right"][i-1]
        f.check(f"prefer {i} 0 {pick}", pick)
        doc = f.docs[i]
        for word in ("left", "right"):
            doc.batch([(0, 4, word)])
            f.update(i)
            doc.travel()
            f.update(i)
    for i, word in enumerate(("left", "right"), 1):
        f.docs[i].batch([(0, 4, word)])
        f.update(i, f"merge {i} 4 0 1 2")
    for i in (2, 1):
        f.docs[i].travel()
        f.update(i)
    f.run(suite)


def cursor(suite, tree):
    f = Family(tree, {"a": "雪β\n"})
    f.open("a")
    f.docs[1].batch([(3, 3, "😀")])
    f.update(1)
    for i, prefix in enumerate(("", "雪", "雪😀", f.docs[1].text)):
        def offsets(text):
            return f"{len(text.encode())} {len(text.encode('utf-16-le'))//2}"
        f.check(f"cursor 1 1 {i}", offsets(prefix) + " " + offsets(f.docs[1].text))
    f.check("cursor 1 1 4", "cursor run 4", True)
    f.run(suite)


def conversion(suite, tree):
    import json
    f = Family(tree, {"a": "α", "b": "z", "c": "x😀!"})
    for name in "abc":
        f.open(name)
    for name, age, end, why in (("stale", 9, 3, "version 9"), ("split", 0, 2, "position 2"),
                                 ("valid", 0, 3, None)):
        rows = []
        for letter in "abc":
            last = letter == "c"
            rows.append({"textDocument": {"uri": "file:///" + letter, "version": age if last else 0},
                         "edits": [{"range": {"start": {"line": 0, "character": int(last)},
                                              "end": {"line": 0, "character": end if last else 1}},
                                    "newText": letter}]})
        f.files[name] = json.dumps({"documentChanges": rows})
        if why:
            f.check("lsp " + name, "lsp " + why, True)
        else:
            for i, doc in f.docs.items():
                a, b = [(0, 2), (0, 1), (1, 5)][i-1]
                doc.batch([(a, b, "abc"[i-1])])
                f.version[i] += 1
            f.check("lsp valid", 5)
    for i, doc in f.docs.items():
        doc.travel()
        f.update(i)
    f.run(suite)


def alternatives(suite, tree):
    import subprocess
    import time
    from check import invoke
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        bad = root / "overlap.vva"
        bad.write_bytes((HERE / "overlap.txt").read_bytes())
        diagnostic = invoke("check", bad, success=False)
        assert "overlap.vva:4:36: E_BORROW slots conflicts with exclusive borrow" in diagnostic, diagnostic
        before = b"".join(f"L{i}\n".encode() for i in range(56))
        f = Family(tree, {"a": before.decode()})
        f.open("a")
        answers = []
        for choice in ("α", "😀"):
            doc = f.docs[1]
            doc.batch([(0, 2, choice)])
            f.update(1)
            after = doc.text.encode()
            answers.append(describe(before, after, git_ranges(root, before, after)))
            doc.travel()
            f.update(1)
        f.check("alternatives 1 4 1 2", " / ".join(answers + ["1"]))
        f.check("alternatives 1 4 2 2", " / ".join([answers[1], answers[1], "0"]))
        for width in (1, 2):
            f.run(suite, width)
        if suite.engine == "native":
            dest = root / "dest"
            dest.mkdir()
            (root / "a").write_bytes(before)
            binary = root / "parallel"
            invoke("build", suite.ir, "-o", binary, "--grant", f"source={root}",
                   "--grant", f"dest={dest}", "--grant", "input", "--grant", "out",
                   "--grant", "threads=2")
            # Repeat only bounded plan reads to make the child observable.
            cmds = f.commands[:11] + [f.commands[11]] * 36
            expected = f.expected[:10] + [f.expected[10]] * 36
            with (root / "reply").open("wb") as output, subprocess.Popen(
                    [binary], stdin=subprocess.PIPE, stdout=output) as proc:
                try:
                    proc.stdin.write(script(cmds))
                    proc.stdin.close()
                    deadline = time.monotonic() + 30
                    peak = 0
                    while proc.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("bounded alternatives")
                        try:
                            peak = max(peak, len(list(Path(f"/proc/{proc.pid}/task").iterdir())))
                        except FileNotFoundError:
                            pass
                        time.sleep(0.0001)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
            assert proc.returncode == 0
            assert (root / "reply").read_text().splitlines() == expected
            print("native task peak", peak, "36 replies checked")
            assert peak >= 2, "second native task not observed"


def sealed(suite, tree):
    import shutil
    from check import invoke
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        shutil.copy(HERE / "window.vva", root)
        path = root / "main.vva"
        twin = (HERE / "seal.txt").read_text()
        path.write_text(twin)
        invoke("run", emit(root), "--engine", suite.engine)
        for column, mistake in [(5, "item.revision = 2;"),
                                (12, "item = Window { revision: 2, start: 2, end: 5 };")]:
            path.write_text(twin.replace("    assert!(item.at(2)", f"    {mistake}\n    assert!(item.at(2)"))
            diagnostic = invoke("check", path, success=False)
            assert f"main.vva:5:{column}: E_SEAL only the defining unit may access a sealed representation through a declared member of window::Window" in diagnostic, diagnostic
    f = Family(tree, {"a": "ab"})
    f.open("a")
    f.docs[1].batch([(0, 1, "c")])
    f.update(1)
    f.check("window 1 1 0 0 2", "window stale 0", True)
    f.check("window 1 1 1 0 2", "2 x6362")
    f.run(suite)


def contracts(suite, tree):
    from check import invoke
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        width = root / "width.vva"
        source = (HERE / width.name).read_text()
        width.write_text(source)
        main = root / "main.vva"
        twin = """mod width;
pub fn main() {
    assert_eq!(width::width(4, 4), 0usize);
}
"""
        main.write_text(twin)
        invoke("run", emit(root), "--engine", suite.engine)
        main.write_text(twin.replace("4, 4", "4, 3"))
        diagnostic = invoke("check", main, success=False)
        assert "main.vva:3:16: E_CONTRACT cannot prove precondition of `width::width`: arg0 <= arg1" in diagnostic, diagnostic
        assert "width.vva:1:1" in diagnostic
        main.write_text(twin)
        width.write_text(source.replace("{ end - start }", "{ end - start + 1 }"))
        trap = invoke("run", emit(root), "--engine", suite.engine, success=False)
        assert "width.vva:2:" in trap and "R0010 postcondition failed" in trap, trap
    f = Family(tree, {"a": "abcde"})
    f.open("a")
    f.check("window 1 0 0 4 4", "0 x")
    f.check("window 1 0 0 4 3", "window order 3", True)
    f.check("window 1 0 0 1 4", "3 x626364")
    f.run(suite)


REVIEW = "review.json moved.txt 1 2 1 2 2 1"
OLD = {"a": "A😀\nkeep\nz", "b": "猫"}
NEW = {"moved.txt": "X\nkeep\n終", "b": "B😀"}


def prepare_move(suite, tree, src, dest):
    import json
    from check import positions
    f = Family(tree, OLD.copy())
    for i, name in enumerate(OLD, 1):
        (src / name).write_text(OLD[name])
        f.open(name)
        doc = f.docs[i]
        doc.batch([(0, len(doc.text.encode()), list(NEW.values())[i-1])])
        f.update(i)
        doc.travel()
        f.update(i)
    f.check("moveoffer taken b 1 2 1", "moveoffer occupied 2", True)
    f.check("moveoffer unsafe ../b 1 2 1", "moveoffer name 2", True)
    f.check("moveoffer " + REVIEW, 2)
    f.check("checkpoint", 1)
    suite.run(src, dest, script(f.commands), f.expected)
    assert not (dest / "taken").exists() and not (dest / "unsafe").exists()
    wire = (dest / "review.json").read_bytes()
    rename, *changes = json.loads(wire)["documentChanges"]
    assert rename == {"kind": "rename", "oldUri": "file:///a", "newUri": "file:///moved.txt"}
    state = {"file:///" + k: (2, v.encode()) for k, v in OLD.items()}
    assert rename["newUri"] not in state
    state[rename["newUri"]] = state.pop(rename["oldUri"])
    for row in changes:
        text = row["textDocument"]
        version, raw = state[text["uri"]]
        assert text["version"] == version
        table = {p: n for n, p in positions(raw.decode()).items()}
        last = len(raw)
        for edit in reversed(row["edits"]):
            a, b = [table[p["line"], p["character"]] for p in
                    (edit["range"]["start"], edit["range"]["end"])]
            assert 0 <= a <= b <= last
            raw = raw[:a] + edit["newText"].encode() + raw[b:]
            last = a
        state[text["uri"]] = version + 1, raw
    assert state == {"file:///" + k: (3, v.encode()) for k, v in NEW.items()}
    return f


def rename(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, dest = Path(folder) / "input", Path(folder) / "dest"
        src.mkdir()
        dest.mkdir()
        prepare_move(suite, tree, src, dest)


def barriers(root):
    import shutil
    scratch = root / "barriers"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    path = scratch / "generation.vva"
    code = path.read_text()
    for name, line in [("before", "    if let Err(e) = dest.rename("),
                       ("after", "    if dest.sync().is_err()")]:
        assert code.count(line) == 1
        stop = f'''    if dest.open_regular("{name}").is_ok() {{
        let marker = dest.create_private("ready").unwrap();
        drop(marker);
        while dest.open_regular("{name}").is_ok() {{}}
    }}
'''
        code = code.replace(line, stop + line)
    path.write_text(code)
    return emit(scratch)


def interrupt(suite, ir, src, dest, cut, command="accept " + REVIEW):
    import os
    import signal
    import subprocess
    import time
    from check import COMPILER
    (dest / cut).touch()
    args = [COMPILER, "run", ir, "--engine", suite.engine, "--grant", f"source={src}",
            "--grant", f"dest={dest}", "--grant", "threads=1", "--grant", "input", "--grant", "out"]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          start_new_session=True) as proc:
        try:
            proc.stdin.write(script(["workspace/1", "recover", command, "checkpoint"]))
            proc.stdin.close()
            deadline = time.monotonic() + 60
            while not (dest / "ready").exists():
                assert proc.poll() is None, (cut, proc.returncode, proc.stdout.read())
                if time.monotonic() > deadline:
                    raise TimeoutError(cut)
                time.sleep(.01)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)
        assert proc.returncode == -signal.SIGKILL


def check_image(raw, serial):
    from review import decode_generation
    expected = {}
    for i, ((old, base), (name, changed)) in enumerate(zip(OLD.items(), NEW.items()), 1):
        nodes = [(0, base.encode(), []), (0, changed.encode(), [])]
        if serial == 2:
            nodes.append((0, changed.encode(), []))
        key = (old if serial == 1 else name).encode()
        expected[key] = (i, serial+1, 0 if serial == 1 else 2, nodes, [])
    assert decode_generation(raw) == (serial, expected)


def recover_move(suite, tree):
    import shutil
    from review import loss_states
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        src, dest = root / "source", root / "base"
        src.mkdir()
        dest.mkdir()
        f = prepare_move(suite, tree, src, dest)
        first = (dest / ".pt-odd").read_bytes()
        check_image(first, 1)
        old_state = f.expected[-1]
        for i, doc in f.docs.items():
            doc.batch([(0, len(doc.text.encode()), list(NEW.values())[i-1])])
            f.version[i] += 1
        total = sum(len(s.encode()) for s in NEW.values())
        f.check("accept " + REVIEW, total)
        new_state = f.expected[-1]
        ir = barriers(root)
        for cut in ("before", "after"):
            out = root / ("cut-" + cut)
            shutil.copytree(dest, out)
            interrupt(suite, ir, src, out, cut)
            after = cut == "after"
            assert (out / ".pt-odd").read_bytes() == first
            assert (out / ".pt-even").exists() == after
            image = (out / (".pt-even" if after else ".pt-staging")).read_bytes()
            check_image(image, 2)
            assert loss_states("rename" if after else "file", first, image) == ({1, 2} if after else {1})
            cmd = ["workspace/1", "recover", "family"]
            reply = ["ok 2", new_state] if after else ["ok 1", old_state]
            if not after:
                cmd += ["accept " + REVIEW, "family", "checkpoint"]
                reply += [f"ok {total}", new_state, "ok 2"]
            cmd += ["accept " + REVIEW, "family"]
            reply += ["err accept version 2", new_state]
            suite.run(src, out, script(cmd), reply, retired=(".pt-staging",))
            assert not (out / ".pt-staging").exists()
            check_image((out / ".pt-even").read_bytes(), 2)
            suite.run(src, out, script(["workspace/1", "recover", "family", "accept " + REVIEW,
                      "do 1 3 undo", "do 2 3 undo", "do 1 4 export", "do 2 4 export"]),
                      ["ok 2", new_state, "err accept version 2", "ok 0", "ok 0",
                       *["ok " + encoded(text.encode()) for text in OLD.values()]])
        print("two SIGKILL cuts, modeled loss before and after rename, single replay and undo")


def move_budget(suite, tree):
    import json
    for count in (32, 33):
        with tempfile.TemporaryDirectory(dir=suite.root) as folder:
            root = Path(folder)
            src, dest = root / "src", root / "dest"
            src.mkdir()
            dest.mkdir()
            f = Family(tree, {"a": "A\nB\n"*32, "b": "A\nB\n"*count})
            for i, name in enumerate(f.files, 1):
                (src / name).write_text(f.files[name])
                f.open(name)
                doc = f.docs[i]
                doc.batch([(0, len(doc.text), doc.text.replace("A", "Y"))])
                f.update(i)
                doc.travel()
                f.update(i)
            if count == 33:
                f.check("moveoffer " + REVIEW, "moveoffer ranges 65", True)
                f.check("accept " + REVIEW, "accept ranges 65", True)
            else:
                f.check("moveoffer " + REVIEW, 2)
                (dest / "changed").write_bytes(b"{}")
                f.check("accept " + REVIEW.replace("review.json", "changed"), "accept offer 1", True)
                for i, doc in f.docs.items():
                    doc.batch([(j, j+2, "Y\n") for j in range(0, len(doc.text), 4)])
                    f.version[i] += 1
                f.check("accept " + REVIEW, 256)
            suite.run(src, dest, script(f.commands), f.expected)
            path = dest / "review.json"
            assert path.exists() == (count == 32)
            if path.exists():
                rows = json.loads(path.read_bytes())["documentChanges"]
                assert [len(r["edits"]) for r in rows[1:]] == [32, 32]
