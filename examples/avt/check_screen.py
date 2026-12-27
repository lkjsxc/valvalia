"""Check avt screen snapshots against a pinned Rust tree and one stale-cursor edit."""
import hashlib
import io
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile

from check import HERE, PIN, changed, compare, run, stream as parser_stream, transitions

WIDTH = "unicode-width-0.2.2"
WIDTH_SHA256 = "b4ac048d71ede7ee76d585517add45da530660ef4390e49b098733c6e897f254"

TRACE_SHA256 = "851a99f8c788c8da5b230f4a415100c9cd397c5f5d4b395d59a2f74de8b20cd0"
RUST_SHA256 = "8cf3cb2f81f1e36dab3b7a39ffd4e59af9bdee2b8a78c0ab42078575b6bb3cbb"


def reference(repo, archive, tmp):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != WIDTH_SHA256:
        raise SystemExit(f"expected {WIDTH}.crate with SHA-256 {WIDTH_SHA256}")
    with tarfile.open(archive) as f:
        f.extractall(tmp, filter="data")
    source = subprocess.check_output(["git", "-C", repo, "archive", PIN, "src"])
    with tarfile.open(fileobj=io.BytesIO(source)) as f:
        f.extractall(tmp, filter="data")
    shutil.copy(HERE / "inspect.rs", tmp / "src")
    with (tmp / "src/engine.rs").open("a") as f:
        f.write('\ninclude!("inspect.rs");\n')

    def rustc(*args):
        subprocess.run(["rustc", *args], cwd=tmp, check=True)

    rustc("--edition=2021", "--crate-name", "unicode_width", "--crate-type=rlib",
          "--cfg", 'feature="cjk"', f"{WIDTH}/src/lib.rs")
    width = ["--extern", "unicode_width=libunicode_width.rlib"]
    rustc("--edition=2024", *width, HERE / "widths.rs")
    compare("width table", (HERE / "width.vva").read_bytes(), run([tmp / "widths"], b""))
    rustc("--edition=2024", "--crate-name", "avt", "--crate-type=rlib", *width, "src/lib.rs")
    rustc("--edition=2024", "--extern", "avt=libavt.rlib", "-L", ".", HERE / "screen_reference.rs")
    return tmp / "screen_reference"


def cases():
    # Keep this first pair small enough to diagnose the stale-cursor control.
    yield ["abcdefghij", (6, 3), "!"]
    yield ["\x1b[31", "m!", "\x1b[0m", "ok"]
    yield ["abcdefgh", "\x1b7", "i", (4, 3), "\x1b8", "J", (9, 2), "\x1b8!"]
    yield ["\x1b[38:2::11:22:33;48;5;255;1;3;4;5;7;9m", "界🙂é", "\b!",
           "\x1b[2;9;23;24;25;27mabc", "\x1b[0m", "\x1b[2;2H\x1b[1X"]
    yield ["abc中🙂d", "\x1b[1;5H\x1b[4hZ", "\x1b[4l\x1b[2P", "\x1b[3@",
           "\x1b[2K", "界\x1b[5b", "\x1b[?7l", "中🙂\b!", "\x1b[?7h"]
    yield ["\x1b)0\x0elqqk", "\r\nx  x\r\nmqqj\x0f", "\x1b(0q\x1b(B", "\x1b#8"]
    yield ["1\r\n2\r\n3", "\x1b[2;3r\x1b[?6h", "\x1bM", "top\nbottom", "\nnew",
           "\x1b[99A", "\x1b[?6l", "\x1b[2L", "\x1b[2M", "\x1b[r"]
    yield [(25, 4), "a\tb\tc", "\x1b[2Z", "\x1b[3g", "\x1b[5G\x1bH\r\tT",
           "\x1b[?5W", "\x1b[3I", (8, 4), (19, 4), "\r\tY"]
    yield ["a\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nh\r\ni", "", (10, 6), (5, 2),
           "\x1b[2J", "\x1b[3J", "\x1b[31mxy\x1b[22J", "\x1bc"]
    yield ["abcdefghi", "\x1b[?1;2004;1049h", "\x1b[?25l\x1b[H\x1b[32malt",
           "\x1b7🙂", (5, 2), "abcdefghijklmno", "\x1b8", (12, 5), "\x1b[?1049l", "!"]
    yield ["abcd", "\x1b[?47h", "\x1b[?1048h", "\x1b[?47l", "\x1b[?47h",
           "\x1b[?1048l", "\x1b[?47l", "\x1b[20h\x1b[?2004h\x1b[!p", "a\nb"]
    yield ["abcdefgh", "\x1b[31", (3, 2), "m!", "\x1b[8;42;9t", "\x1bc"]
    yield ["\x1b[1;3;4;5;7;9m", "\x901$t2;8;1;@;@;I;0;2;@;BBBB\x9c", "a"]
    yield [(0, 0), "界", "x", "🙂", (8, 2), "end"]
    for text in ["🙂🙂🙂🙂🙂", "abc中de界f", "abc   def   ", "漢字\r\n\r\n "]:
        yield [text, "\x1b7", (3, 2), (1, 4), (9, 4), "\x1b8", "!", (5, 1), (8, 3)]

    rng = random.Random(422030)
    parts = ["ab", "xy🙂", "中", "   ", "0123456789", "\r\n", "\n", "\b", "\t",
             "\x1bM", "\x1b7", "\x1b8", "\x1b[1;2H", "\x1b[2;3r", "\x1b[31;44m",
             "\x1b[0m", "\x1b[?1049h", "\x1b[?1049l", "\x1b[?6h", "\x1b[?6l",
             "\x1b[4h", "\x1b[4l", "\x1b[?7l", "\x1b[?7h", "\x1b[2J", "\x1b[!p"]
    parts += ["\x1b[2" + op for op in "@ABCDEFGLMPSTXbJK"]
    for _ in range(16):
        yield [(rng.randrange(1, 13), rng.randrange(1, 6))
               if rng.randrange(6) == 0 else rng.choice(parts) for _ in range(32)]


def stream():
    data = bytearray()
    labels = []
    for i, case in enumerate(cases()):
        for j, item in enumerate(case):
            labels.append(f"case {i} step {j} {item!r}")
            if isinstance(item, tuple):
                data.extend(f"{item[0]}x{item[1]}".encode() + b"\xfc")
            else:
                data.extend(item.encode() + b"\xfe")
        if data[-1] == 0xfc:
            labels.append(f"case {i} final empty feed")
            data.append(0xfd)
        else:
            data[-1] = 0xfd
    # Reuse the exact continuous, restored and state-transition feeds of check.py.
    parser = parser_stream(False) + parser_stream(True) + transitions()
    data.extend(parser)
    labels.extend(f"parser feed {i}" for i, b in enumerate(parser) if b >= 0xfd)
    return bytes(data), labels


def frames(output, labels):
    result = output.split(b"\n.\n")
    if result[-1] or len(result) != len(labels) + 1:
        raise SystemExit(f"expected {len(labels)} frames, got {len(result) - 1}")
    return result[:-1]


def check(compiler, repo, archive, tmp):
    rust = reference(repo, archive, tmp)
    data, labels = stream()
    answer = run([rust], data)
    if hashlib.sha256(data).hexdigest() != TRACE_SHA256:
        raise SystemExit("screen trace changed")
    if hashlib.sha256(answer).hexdigest() != RUST_SHA256:
        raise SystemExit("Rust screen snapshots changed")
    expected = frames(answer, labels)
    print(len(labels), "frames,", data.count(b"\xfc"), "resizes,", len(answer), "bytes")
    print("input", hashlib.sha256(data).hexdigest())
    print("Rust ", hashlib.sha256(answer).hexdigest(), flush=True)

    for name in ["screen.vva", "ansi.vva", "buffer.vva", "width.vva", "snapshot.vva"]:
        shutil.copy(HERE / name, tmp)
    changed(tmp, "terminal.vva", "terminal.vva",
            "self.cursor.pos = pos;", "self.cursor.pos.y = pos.y;")
    short = b"abcdefghij\xfe6x3\xfc"
    right = run([rust], short)
    stale = right.replace(b"\n4 1 false true ", b"\n2 1 false true ")
    if stale == right or right.count(b"\n4 1 false true ") != 1:
        raise SystemExit("reference resize must move cursor from (2,1) to (4,1)")

    for engine in ["interpreter", "native"]:
        flags = ["--engine", engine, "--grant", "input", "--grant", "out"]
        actual = frames(run([compiler, "run", HERE / "screen.vva", *flags], data), labels)
        for label, a, b in zip(labels, expected, actual, strict=True):
            compare(f"{engine} {label}", a, b)
        wrong = run([compiler, "run", tmp / "screen.vva", *flags], short)
        compare(engine + " stale cursor control", stale, wrong)
        print(f"{engine} matched {len(actual)} frames, rejected stale column 2 instead of 4", flush=True)
    print(f"complete: {len(labels) * 2} of {len(labels) * 2} frames and 2 of 2 controls")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: python3 check_screen.py VALVALIA AVT_GIT_TREE UNICODE_WIDTH_CRATE")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            check(sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]), Path(tmp))
    except (Exception, SystemExit) as error:
        print(f"failed: incomplete comparison of 8311 frames and one control per engine: {error}",
              file=sys.stderr)
        raise
