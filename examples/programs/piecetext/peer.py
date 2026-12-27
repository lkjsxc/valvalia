"""Run the pinned peer on Piece Text's raw request, then feed its reply back."""
import os
from pathlib import Path
import subprocess
import tempfile

from check import emit, encoded, invoke

REV = "1527f0dbec41b060de7102deaa602885a3d5b8e8"
PEER = "examples/programs/spangrep"


def check_peer(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as temp:
        root = Path(temp)
        peer = pinned(root)
        source, dest = root / "source", root / "dest"
        source.mkdir()
        dest.mkdir()
        start = "A:12\nxxAA:34\r\nAA:56"
        (source / "a").write_bytes(start.encode())
        pattern = "AA:[0-9]+"
        prefix = ["workspace/1", "open a", "do 1 0 edit 0 0 x41", "do 1 1 mark sel 0 L 5 R"]
        initial = tree(start)
        initial.batch([(0, 0, "A")])
        initial.mark("sel", 0, "L", 5, "R")
        log = initial.text.encode()
        request = b"find\n" + pattern.encode() + b"\n" + log
        replies = ["ok 1", f"ok {len(log)}", "ok 2"]
        script = prefix + [f"find 1 2 {encoded(pattern.encode())} query"]
        suite.run(source, dest, ("\n".join(script) + "\n").encode(), replies + [f"ok {len(request)}"])
        wire = (dest / "query").read_bytes()
        assert wire == request
        records = invoke("run", peer, "--engine", suite.engine, "--grant", "input",
                         "--grant", "out", "--grant", "threads=1", data=wire).encode()
        (source / "actual").write_bytes(records)
        oracle = subprocess.check_output(["grep", "-aEnbo", pattern], input=log,
                                         env=dict(os.environ, LC_ALL="C"), timeout=5)
        expected = []
        edits = []
        for hit in oracle.splitlines():
            number, start, data = hit.split(b":", 2)
            a = int(start)
            b = a + len(data)
            assert log[a:b] == data
            edits.append((a, b, "雪"))
            expected.extend([b"S:" + number, b"M:" + number + b":" + start + b":" + str(b).encode() + b":" + data])
        assert len(edits) == 3 and records == b"\n".join(expected + [b"C:3", b""])
        bad = [
            (b"S:1\nM:1:0:5:AA:13\nC:1\n", "record 2"),
            (b"S:2\nM:2:0:5:AA:12\nC:1\n", "record 2"),
            (b"S:1\nM:1:0:5:AA:12\nM:1:1:5:A:12\nC:1\n", "record 3"),
            (b"S:2\nM:2:13:14:\r\nC:1\n", "position 14"),
            (records[:-1], "record 7"),
            (records + b"S:1\n", "record 8"),
            (b"S:1\nM:1:1:1:\nC:1\n", "record 2"),
            (b"S:1\nC:0\n", "record 2"),
        ]
        for i, (reply, fault) in enumerate(bad):
            (source / f"bad{i}").write_bytes(reply)
            prefix.append(f"matches 1 2 x bad{i}")
            replies.append(f"err matches {fault}")
        prefix.append("matches 1 2 xe99baa actual")
        replies.append("ok 3")
        initial.batch(edits)
        initial.commands.clear()
        initial.expected.clear()
        initial.state()
        prefix.extend("do 1 3 " + cmd for cmd in initial.commands)
        replies.extend(initial.expected)
        prefix.extend(["matches 1 2 x actual", "find 1 3 x61 refused", "do 1 3 undo", "do 1 4 export"])
        replies.extend(["err matches version 2", "err find ascii 0", "ok 2", "ok " + encoded(log)])
        suite.run(source, dest, ("\n".join(prefix) + "\n").encode(), replies)
        assert not (dest / "refused").exists()
        print(suite.engine, REV, "Span Grep and GNU grep", edits)


def pinned(root):
    archive = subprocess.check_output(
        ["git", "archive", REV, PEER, "LICENSE", "NOTICE"], timeout=15)
    subprocess.run(["tar", "-xf", "-", "-C", root], input=archive, timeout=15, check=True)
    assert (root / "LICENSE").is_file() and (root / "NOTICE").is_file()
    return emit(root / PEER)
