"""Pin the independent Build Mill direct entry, plus a separate cold oracle."""
import struct
import subprocess

from check import (HERE, STREAM, TIMEOUT, client, frame, multi, parse_log, replicated,
                   run, same, seal, snapshot, status)
from continuous import polling, at
from rotate import budget

MILL = "760d8633fa37e709013dcda71631b80b958cdd6f"
PROGRAM = "examples/programs/buildmill"
SPEC = b"""build *
join joined join 00ff left right
pack packed archive - @join left
zero empty copy - nothing
"""


def reference(left, right):
    joined = left + b"\0\xff" + right
    packed = b"".join(struct.pack("<H", len(item)) + item for item in (joined, left))
    return {b"joined": joined, b"packed": packed, b"empty": b""}


def index(slot, rows):
    data = b"CLM\1" + bytes([slot, len(rows)])
    for name, value in sorted(rows.items()):
        data += bytes([len(name)]) + name + struct.pack(">I", len(value)) + seal(value)[-4:]
    return data


def build(suite, ir, src, work, slot, expected):
    result = run(*suite.command(ir), "--grant", f"src={src}", "--grant", f"work={work}",
                 "--grant", "input", "--grant", "out", data=SPEC)
    same(result.splitlines()[-1], b"generation %d" % slot)
    same((work / "current").read_bytes(), bytes([slot]))
    directory = work / f"files{slot}"
    same({p.name.encode(): p.read_bytes() for p in directory.iterdir()}, expected)


def publish(suite, uploader, root, port, name, width, refusal=None):
    cmd = [*suite.command(uploader), "--grant", "args", "--grant", f"root={root}",
           "--grant", f"peer=127.0.0.1:{port}", "--grant", "clock", "--grant", "ready",
           "--grant", f"threads={width}", "--grant", "out", "--grant", "status",
           "--", name]
    result = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT)
    same(result.stderr, b"")
    if refusal is not None:
        same(result.returncode, 1)
        same(result.stdout.split()[:2], [b"REFUSED", refusal])
    else:
        same(result.returncode, 0)
        return result.stdout


def mill(suite):
    directory = suite.fresh()
    archive = directory / "mill.tar"
    run("git", "archive", "-o", archive, MILL, PROGRAM, "LICENSE", "NOTICE")
    run("tar", "-xf", archive, "-C", directory)
    builder = suite.emit(directory / PROGRAM / "main.vva", "buildmill")
    uploader = suite.emit(HERE / "upload.vva", "upload")
    src, work = suite.fresh(), suite.fresh()
    leader, follower = replicated(suite), replicated(suite)
    budget(leader, 4, 20000)
    polling(follower)
    right = b"right\0\r\n"
    (src / "right").write_bytes(right)
    (src / "nothing").write_bytes(b"")
    all_rows = {}
    with suite.server(leader) as port, client(port) as c:
        for slot, left in enumerate([b"one", b"two\xff"], 1):
            (src / "left").write_bytes(left)
            expected = reference(left, right)
            build(suite, builder, src, work, slot, expected)
            build(suite, builder, src, suite.fresh(), 1, expected)
            name = f"build{slot}"
            marker = index(slot, expected)
            same(publish(suite, uploader, work, port, name, slot), marker)
            rows = {name.encode() + b"/" + key: value for key, value in sorted(expected.items())}
            rows[b"@" + name.encode()] = marker
            base = (slot - 1) * 4
            tail = (leader / "tail").read_bytes()
            same(tail, b"".join(frame(base + i, 1, key, value)
                                for i, (key, value) in enumerate(rows.items(), 1)))
            if base:
                same((leader / "snapshot").read_bytes(), snapshot(all_rows, base, STREAM))
            all_rows.update(rows)
            same(parse_log(tail, base)[base + 4], rows)
            status(c, base, base + 4)
        suite.passed("10.build", "direct Build Mill join/archive and changed source vs two cold builds, manifest last")
        with suite.follow(follower, port) as rp, client(rp) as reader:
            at(reader, 8)
            keys = list(all_rows) + [b"build1/missing", b"build2/empty"]
            reader.ask(multi(all_rows, keys), b"MGET", *keys)
            reader.get(b"build1/empty", b"")
            reader.get(b"build2/missing", None)
        suite.passed("10.rotate", "both generations after rotation, Threads 1 and 2, empty and absent")
        selected = work / "files2"
        (selected / "packed").write_bytes(b"x" * 4097)
        publish(suite, uploader, work, port, "big", 1, b"size")
        status(c, 4, 8)
        (selected / "packed").write_bytes(b"x" * 4096)
        before = {p.name.encode(): p.read_bytes() for p in selected.iterdir()}
        same(publish(suite, uploader, work, port, "limit", 2), index(2, before))
        c.get(b"limit/packed", b"x" * 4096)
        # A 15-byte build and 48-byte output exactly fill the key.
        longest = "N" * 48
        (selected / longest).write_bytes(b"data")
        entries = {**before, longest.encode(): b"data"}
        same(publish(suite, uploader, work, port, "A" * 15, 2), index(2, entries))
        c.get(b"A" * 15 + b"/" + longest.encode(), b"data")
        publish(suite, uploader, work, port, "A" * 16, 1, b"build")
        (selected / (longest + "B")).write_bytes(b"")
        publish(suite, uploader, work, port, "wide", 1, b"name")
        c.get(b"@wide", None)
        (work / "current").write_bytes(b"\3")
        publish(suite, uploader, work, port, "bad", 1, b"selector")
        c.get(b"@bad", None)
        suite.passed("10.selector", "selected directory checked before network, exact artifact limit and bad selector")
