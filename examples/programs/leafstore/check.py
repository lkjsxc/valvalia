"""Independent byte-for-byte model for Leaf Store."""
import argparse
import fcntl
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MAIN = HERE.relative_to(ROOT) / "main.vva"
COMPILER = os.environ["VALVALIA_COMPILER"]


def hx(b):
    return b.hex() or "-"


class Model:
    def __init__(self):
        self.rows = {}
        self.commands = []
        self.expected = []

    def put(self, k, v):
        self.commands.append(f"put {hx(k)} {hx(v)}")
        self.rows[k] = v

    def delete(self, k):
        self.commands.append(f"delete {hx(k)}")
        self.rows.pop(k, None)

    def get(self, k):
        self.commands.append(f"get {hx(k)}")
        self.expected.append(hx(self.rows[k]) if k in self.rows else "?")

    def select(self, lo=b"", hi=None, minimum=0, limit=1000):
        upper = hx(hi) if hi is not None else "*"
        self.commands.append(f"select {hx(lo)} {upper} {minimum} {limit}")
        matches = [hx(k) for k, v in sorted(self.rows.items())
                   if k >= lo and (hi is None or k < hi) and len(v) >= minimum]
        self.expected.extend(matches[:limit])
        self.expected.append(".")

    def scan(self, lo=b"", hi=None):
        self.commands.append(f"scan {hx(lo)} {hx(hi) if hi is not None else '*'}")
        self.expected.extend(f"{hx(k)} {hx(v)}" for k, v in sorted(self.rows.items())
                             if k >= lo and (hi is None or k < hi))
        self.expected.append(".")


def deletions(m):
    # Collapse multiple levels, with misses interspersed.
    keys = list(m.rows)
    random.Random(991).shuffle(keys)
    for i, k in enumerate(keys):
        m.delete(k)
        m.get(k)
        if i % 41 == 0:
            m.delete(k)
            m.scan()
    m.scan()

    # Split ten records 5+5, then lend from right to left and vice versa.
    for extra, victim in [(11, 1), (0, 10)]:
        for k in [*range(1, 11), extra]:
            m.put(bytes([k]), bytes([k + 50]))
        m.delete(bytes([victim]))
        m.scan()
        for k in sorted(m.rows):
            m.delete(k)
        m.scan()

    # Delete while inserting and overwriting across separator boundaries.
    r = random.Random(440)
    for i in range(250):
        key = bytes([r.randrange(60)])
        if r.randrange(2):
            m.put(key, r.randbytes(5))
        else:
            m.delete(key)
        if i % 25 == 0:
            m.scan()
    m.scan()


def workload(through):
    m = Model()
    if through >= 5:
        m.select()
        m.select(b"", b"")
    r = random.Random(812)
    keys = [b"", b"\xff" * 23, b"\0", b"\0\0"]
    keys += [r.randbytes(r.randint(1, 12)) for _ in range(300)]
    for i in range(2000):
        k = r.choice(keys)
        op = r.randrange(100)
        if op < 55:
            m.put(k, r.randbytes(r.randint(0, 24)))
        elif op < 98:
            m.get(k)
        else:
            m.scan(k, r.choice(keys))
    if through >= 3:
        m.commands.append("reload")
    m.scan()
    if through >= 5:
        m.select(b"", b"\x00\x00", 0)
        m.select(b"\x00", b"\xff", 11, 29)
        m.select(b"\xff" * 23)
    if through >= 2:
        m.commands.insert(0, "audit")
        deletions(m)
    if through >= 3:
        m.commands.append("reload")
        m.scan()
    return m


def split_image():
    # Exactly one split. Construct all bytes, including the unused space,
    # without interpreting the store's output or asking it for page IDs.
    m = Model()
    m.commands.append("audit")
    keys = [b"", b"\x00", b"\x00\x00", b"\x00\xff", b"a", b"a\x00",
            b"b", b"\x7f", b"\x80", b"\xff" * 23]
    for i, k in enumerate(reversed(keys)):
        m.put(k, bytes([i]) * 24)
    m.put(b"a", b"")
    rows = sorted(m.rows.items())

    def page(tag, link, entries):
        b = bytearray(512)
        struct.pack_into("<BBxxI", b, 0, tag, len(entries), link)
        for i, (key, value) in enumerate(entries):
            struct.pack_into("<B23sB24s", b, 16 + 49*i, len(key), key, len(value), value)
        return b

    image = bytearray(struct.pack("<8sII496x", b"LEAF0001", 3, 4))
    image += page(1, 2, rows[:5])
    image += page(1, 0, rows[5:])
    image += page(2, 0, [(keys[0], struct.pack("<I", 1)), (keys[5], struct.pack("<I", 2))])
    for i in range(4):
        seal_page(image, i)
    m.commands.extend(["image", "reload", "image"])
    m.expected.extend([image.hex(), image.hex()])
    for key in keys:
        m.get(key)
    m.scan()
    return m


class Mismatch(AssertionError):
    def __init__(self, pos, actual, expected):
        self.actual = actual
        self.expected = expected
        super().__init__((pos, actual[pos:pos+100], expected[pos:pos+100]))


def run(engine, program, model, entry="memory", work=None):
    command = [COMPILER, "run", program, "--engine", engine, "--entry", entry,
               "--grant", "input", "--grant", "out"]
    if work is not None:
        command.extend(["--grant", f"work={work}"])
    data = "".join(c + "\n" for c in model.commands).encode()
    expected = "".join(c + "\n" for c in model.expected).encode()
    p = subprocess.run(command, cwd=ROOT, input=data, stdout=subprocess.PIPE, timeout=3600)
    p.check_returncode()
    if p.stdout != expected:
        pos = next((i for i, (a, b) in enumerate(zip(p.stdout, expected)) if a != b),
                   min(len(expected), len(p.stdout)))
        raise Mismatch(pos, p.stdout, expected)
    return len(model.expected)


def disk_runs(engine, program, root, through):
    # Grow past both cache capacities, force dirty eviction and later
    # merge across frames. Compare the same script with direct memory.
    m = Model()
    m.commands.append("audit")
    keys = [i.to_bytes(2, "big") for i in range(100)]
    for i, key in enumerate(keys):
        m.put(key, bytes([i, 255 - i]))
    m.scan()
    if through >= 5:
        m.select()
        m.select(keys[4], keys[95], 1, 60)
    for k in keys[::3]:
        m.delete(k)
    for k in keys[1::11]:
        m.put(k, b"")
    m.scan(keys[9], keys[70])
    m.scan()
    if through >= 5:
        m.select(keys[9], keys[70], 2, 15)
        m.select(keys[1], keys[99], 0, 0)
        m.select(keys[70], keys[9])
        m.select(keys[40], keys[40])
        m.select(keys[17], None, 3)
        m.select(b"\xff", None)
    matched = run(engine, program, m)
    m.commands.append("evicted")

    opened = Model()
    opened.commands.append("audit")
    opened.rows = m.rows.copy()
    for k in keys:
        opened.get(k)
    opened.scan()
    opened.scan(keys[11], keys[99])

    if through >= 5:
        opened.select(keys[13], None, 1, 80)
        opened.select(keys[21], keys[37], 0, 40)

    previous = None
    for entry in ("small", "main"):
        work = root / entry
        work.mkdir()
        matched += run(engine, program, m, entry, work)
        image = (work / "tree").read_bytes()
        if len(image) % 512 or len(image) <= 17 * 512:
            raise AssertionError(("page count", len(image)))
        if previous is not None and previous != image:
            raise AssertionError("file differs by cache width")
        previous = image
        matched += run(engine, program, opened, entry, work)
        if (work / "tree").read_bytes() != image or (work / "tree.next").exists():
            raise AssertionError("unexpected rewrite or leftover working image")
    return matched


def checksum(data):
    value = 2166136261
    for byte in data:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return struct.pack("<I", value)


def seal_page(image, page):
    start = 512 * page
    prefix = struct.pack("<I", page)
    image[start+508:start+512] = checksum(prefix + image[start:start+508])


def record(serial, kind, k, v):
    body = struct.pack("<IIBBBx", 16 + len(k) + len(v), serial, kind, len(k), len(v)) + k + v
    return body + checksum(body)


def transaction(serial, changes):
    parts = [record(serial, 2 if value is None else 1, key, value or b"")
             for key, value in changes]
    marker = record(serial, 3, struct.pack("<I", len(parts)), checksum(b"".join(parts)))
    return [*parts, marker]


def expect_error(*commands, errno, op, page="-"):
    model = Model()
    model.commands = list(commands)
    model.expected = [f"error {errno} {op} {page}"]
    return model


def log_runs(engine, program, root):
    work = root / "logging"
    work.mkdir()
    wal = work / "wal"
    tree = work / "tree"
    seed = Model()
    seed.commands.append("audit")
    seed.put(b"a", b"old")
    seed.scan()
    matched = run(engine, program, seed, "main", work)
    baseline = tree.read_bytes()
    first = b"".join(transaction(1, [(b"a", b"old")]))
    if wal.read_bytes() != first:
        raise AssertionError("standalone log bytes")

    # Parse failures must leave the entire file unapplied, including its
    # well-formed prefix. The next session must discard the scratch file.
    (work / "bad").write_text("put 62 03\ndelete 61\nput 63 gg\n")
    failed = expect_error("audit", "batch bad", errno=22, op="batch")
    matched += run(engine, program, failed, "main", work)
    if wal.read_bytes() != first or tree.read_bytes() != baseline:
        raise AssertionError("invalid batch changed committed storage")

    changes = [(b"b", b"\x03"), (b"a", None), (b"c", b""),
               (b"b", b"\x05"), (b"missing", None)]
    second = transaction(2, changes)
    updates = Model()
    updates.rows = seed.rows.copy()
    for key, value in changes:
        if value is None:
            updates.delete(key)
        else:
            updates.put(key, value)
    (work / "mixed").write_text("\n".join(updates.commands) + "\n")
    updates.commands = ["audit", "batch mixed"]
    updates.scan()
    matched += run(engine, program, updates, "small", work)
    committed = first + b"".join(second)
    if wal.read_bytes() != committed or struct.unpack_from("<I", tree.read_bytes(), 16)[0] != 2:
        raise AssertionError("mixed transaction bytes")

    # Reopen an old tree with an independent log. Stop before the marker,
    # inside it and after it. Only the last state contains any batch change.
    for tail, complete in ((b"".join(second[:-1]), False),
                           (b"".join(second)[:-1], False),
                           (b"".join(second), True)):
        tree.write_bytes(baseline)
        wal.write_bytes(first + tail)
        reopened = Model()
        reopened.rows = (updates if complete else seed).rows.copy()
        reopened.commands.append("audit")
        reopened.scan()
        matched += run(engine, program, reopened, "main", work)
        if wal.read_bytes() != (committed if complete else first):
            raise AssertionError("tail truncation")

    # A bad checksum and a reordered group of individually sound records
    # are both faults. Neither may publish a partial image.
    damaged = bytearray(committed)
    damaged[len(first) + 12] ^= 1
    reordered = first + second[1] + second[0] + b"".join(second[2:])
    for bad in (damaged, reordered):
        tree.write_bytes(baseline)
        wal.write_bytes(bad)
        matched += run(engine, program, expect_error("scan - *", errno=74, op="journal"), "main", work)
        if tree.read_bytes() != baseline or wal.read_bytes() != bad:
            raise AssertionError("corrupt journal changed durable files")
    return matched


def check_extent(image, serial, empty):
    # 55 ascending keys split into eleven leaves, two parents and one root.
    root, pages, applied, free = struct.unpack_from("<IIII", image, 8)
    if (len(image), pages, applied) != (15 * 512, 15, serial):
        raise AssertionError(("extent", len(image), pages, applied))
    unused = set()
    while free:
        if free >= pages or free in unused or free == root:
            raise AssertionError(("bad free link", free))
        unused.add(free)
        frame = image[512 * free:512 * (free + 1)]
        if frame[:4] != bytes(4) or frame[8:508] != bytes(500):
            raise AssertionError(("uncleared page", free))
        free = struct.unpack_from("<I", frame, 4)[0]
    if len(unused) != (13 if empty else 0):
        raise AssertionError(("free pages", unused))


def checkpoint_runs(engine, program, root):
    work = root / "reuse"
    work.mkdir()
    wal = work / "wal"
    tree = work / "tree"
    keys = [bytes([i]) for i in range(55)]
    matched = 0
    rows = {}
    for serial in range(1, 7):
        empty = serial % 2 == 0
        changes = [(k, None if empty else bytes([serial]) + k) for k in keys]
        m = Model()
        m.rows = rows
        for key, value in changes:
            if empty:
                m.delete(key)
            else:
                m.put(key, value)
        (work / "change").write_text("\n".join(m.commands) + "\n")
        group = b"".join(transaction(serial, changes))
        if serial == 2:
            # Simulate a stop after commit, before publishing the new tree.
            wal.write_bytes(group)
            m.commands = ["audit"]
        else:
            m.commands = ["audit", "batch change"]
        m.scan()
        m.commands.append("checkpoint")
        m.scan()
        matched += run(engine, program, m, "small", work)
        image = tree.read_bytes()
        check_extent(image, serial, empty)
        if wal.read_bytes():
            raise AssertionError("checkpoint retained log bytes")
        if serial == 2:
            # Now the new image reached disk, but the old log survived.
            wal.write_bytes(group)
            after = Model()
            after.commands = ["audit", "checkpoint"]
            after.scan()
            matched += run(engine, program, after, "main", work)
            if tree.read_bytes() != image or wal.read_bytes():
                raise AssertionError("checkpoint replay diverged")

    # The last drain leaves just a root and a chain of spare pages.
    # A cycle, a link to a live page, a high link and lost pages all fail.
    live, count, _, head = struct.unpack_from("<IIII", image, 8)
    for link in (head, live, count, 0):
        malformed = bytearray(image)
        struct.pack_into("<I", malformed, 512 * head + 4, link)
        seal_page(malformed, head)
        tree.write_bytes(malformed)
        lost = min(set(range(1, count)) - {live, head})
        error = expect_error("scan - *", errno=22, op="verify", page=link or lost)
        matched += run(engine, program, error, "small", work)
        if tree.read_bytes() != malformed or wal.read_bytes():
            raise AssertionError("malformed free list changed durable state")
    tree.write_bytes(image)

    # A later change in the very same session must be logged from byte
    # zero with the next serial and survive loss of the working image.
    tail = Model()
    tail.commands = ["audit", "checkpoint"]
    tail.put(b"last", b"value")
    tail.scan()
    matched += run(engine, program, tail, "main", work)
    if wal.read_bytes() != b"".join(transaction(7, [(b"last", b"value")])):
        raise AssertionError("log did not restart at offset zero")
    tree.write_bytes(image)
    tail.commands = ["audit", "scan - *"]
    matched += run(engine, program, tail, "small", work)
    return matched


def escape(text):
    return "".join("".join(f"%{n:02x}" for n in c.encode())
                   if c == "%" or c.isspace() or ord(c) < 32 or 127 <= ord(c) <= 159 else c
                   for c in text)


def typed_rows():
    binary = [b"", b"\0", b"a", b"a\0", b"\xff" * 23, b"\x80", b"\x7f",
              b"\xfe", b"9", b"2", b"1", b"z", b"a"]
    yield "bytes", [(k, bytes([i]) * (i*2), hx(k), hx(bytes([i]) * (i*2)))
                    for i, k in enumerate(binary)]

    text = ["", "?", "*", "a", "é", "e\u0301", "a b", "東", "á", "🌱", "@",
            "x" * 23, "%", "a\0", "line\nbreak", "a"]
    pairs = [(k, "🌱" * 6 if i == 0 else f"{i}\u3000{k}" if len(k) < 10 else "ok")
             for i, k in enumerate(text)]
    yield "text", [(k.encode(), v.encode(), "@" + escape(k), "@" + escape(v))
                   for k, v in pairs]

    ids = [0, 2**64-1, 256, 2**63, 2**32-1, 2**32, 10, 2, 65536, 255, 65535, 1, 256]
    records = []
    for i, key in enumerate(ids):
        quantity, cents = 2**32-1-i, i * 213
        label = ["", "black tea", "x" * 16, "milk,1%", "米"][i % 5]
        raw = struct.pack("<II", quantity, cents) + label.encode()
        fields = f"{quantity},{cents},{escape(label)}"
        records.append((key.to_bytes(8, "big"), raw, str(key), fields))
    yield "record", records


def codec_runs(engine, program, root):
    matched = 0
    for kind, changes in typed_rows():
        work = root / kind
        work.mkdir()
        prefix = f"as {kind} "
        model = Model()
        model.commands.append("audit")
        rows = {}
        journal = bytearray()
        for serial, (k, v, key, value) in enumerate(changes, 1):
            model.commands.append(f"{prefix}put {key} {value}")
            rows[k] = (key, value)
            model.rows[k] = v
            journal.extend(b"".join(transaction(serial, [(k, v)])))
        keys = sorted(rows)
        for k in keys:
            key, value = rows[k]
            model.commands.append(f"{prefix}get {key}")
            model.expected.append(value)
        removed = keys[4]
        name, _ = rows.pop(removed)
        model.rows.pop(removed)
        model.commands.extend([f"{prefix}delete {name}", f"{prefix}get {name}"])
        model.expected.append("?")
        journal.extend(b"".join(transaction(len(changes)+1, [(removed, None)])))
        model.scan()
        matched += run(engine, program, model, "small", work)
        if (work / "wal").read_bytes() != journal:
            raise AssertionError((kind, "wrong encoding in journal"))

        reopened = Model()
        reopened.commands.append("audit")
        for lo, hi in [(keys[0], None), (keys[2], keys[-1]), (keys[-1], keys[2])]:
            start = rows[lo][0]
            end = rows[hi][0] if hi is not None else "*"
            reopened.commands.append(f"{prefix}scan {start} {end}")
            reopened.expected.extend(f"{key} {value}" for k, (key, value) in sorted(rows.items())
                                     if k >= lo and (hi is None or k < hi))
            reopened.expected.append(".")
        reopened.rows = model.rows.copy()
        reopened.scan()
        matched += run(engine, program, reopened, "main", work)

    # Bad fields fail before any commit. Invalid raw data remains readable
    # through the byte interface but cannot produce a typed row.
    for line in ["text put @%ff @a", "text put @" + "茶" * 8 + " @",
                 "record put 18446744073709551616 0,1,a",
                 "record put 1 0,1," + "a" * 17]:
        work = root / line.split()[0]
        before = (work / "wal").read_bytes()
        bad = expect_error("audit", "as " + line, errno=22, op="codec")
        matched += run(engine, program, bad, "main", work)
        if (work / "wal").read_bytes() != before:
            raise AssertionError((line, "bad field was logged"))
    for raw, command in [("put 61 ff", "as text get @a"),
                         ("put 61 ff", "as record scan 0 *"),
                         ("put 0000000000000001 ff", "as record get 1")]:
        matched += run(engine, program, expect_error("audit", raw, command, errno=74, op="codec"))
    return matched


def verify_runs(engine, program, root):
    work = root / "verify"
    work.mkdir()
    tree = work / "tree"
    wal = work / "wal"
    build = Model()
    build.commands.append("audit")
    for i in range(15):
        build.put(bytes([i]), bytes([i + 32]))
    build.delete(b"\x00")
    build.commands.append("verify")
    build.expected.append("ok")
    build.scan()
    matched = run(engine, program, build)
    build.commands.append("checkpoint")
    matched += run(engine, program, build, "small", work)
    pristine = tree.read_bytes()
    kinds = [pristine[n] for n in range(0, len(pristine), 512)]
    if kinds != [ord("L"), 1, 0, 2, 1]:
        raise AssertionError(("verify fixture layout", kinds))
    clean = Model()
    clean.commands = ["verify"]
    clean.expected = ["ok"]
    matched += run(engine, program, clean, "main", work)
    if tree.read_bytes() != pristine:
        raise AssertionError("verify changed clean bytes")

    def reject(image, number, operation, page):
        tree.write_bytes(image)
        bad = expect_error("verify", errno=number, op=operation, page=page)
        count = run(engine, program, bad, "main", work)
        if tree.read_bytes() != image or wal.read_bytes():
            raise AssertionError(("changed damaged image", page))
        return count

    # Damage the header, a live value, unused space on a retired page,
    # an interior pointer and the checksum on the other live leaf.
    for page, offset in enumerate([8, 41, 507, 41, 511]):
        image = bytearray(pristine)
        image[512 * page + offset] ^= 0x80
        matched += reject(image, 74, "checksum", page)
    swapped = pristine[:512] + pristine[2048:] + pristine[1024:2048] + pristine[512:1024]
    matched += reject(swapped, 74, "checksum", 1)
    matched += reject(pristine[:-1], 22, "open", 0)
    matched += reject(pristine[:511], 5, "read", 0)

    # Restore the correct digest after damaging the leaf chain to ensure
    # the independent walk still runs. The next leaf has ID four.
    image = bytearray(pristine)
    struct.pack_into("<I", image, 512 + 4, 0)
    seal_page(image, 1)
    matched += reject(image, 22, "verify", 4)
    tree.write_bytes(pristine)
    missing = expect_error("batch missing", errno=2, op="io")
    matched += run(engine, program, missing, "main", work)
    matched += run(engine, program, clean, "main", work)
    return matched


def cut_history():
    # Model changes become visible only at the extra write for each marker.
    model = Model()
    model.commands.append("matrix")
    randomizer = random.Random(1931)
    records = []
    committed = {}
    rows = {}
    size = 0
    for serial in range(1, 21):
        group = []
        for i in range(3):
            step = (serial - 1) * 3 + i
            index = step if step < 21 else randomizer.randrange(28)
            key = bytes([index]) if index != 0 else b""
            if step >= 21 and step % 3 == 0:
                value = None
                model.delete(key)
                rows.pop(key, None)
            else:
                value = randomizer.randbytes(step % 25)
                model.put(key, value)
                rows[key] = value
            group.append((key, value))
        model.commands.append("commit")
        for piece in transaction(serial, group):
            size += len(piece)
            records.append(size)
        committed[len(records)] = (serial, size, rows.copy())

    def state(kind, n, length, snapshot):
        serial, good, expected = snapshot
        model.expected.append(f"{kind} {n} {length} {good} {serial}")
        model.expected.extend(f"{hx(k)} {hx(v)}" for k, v in sorted(expected.items()))
        model.expected.append(".")

    before = (0, 0, {})
    state("stop", 0, 0, before)
    for n, length in enumerate(records, 1):
        after = committed.get(n, before)
        state("stop", n, length, after)
        state("tear", n, length - 1, before)
        before = after
    if len(records) != 80 or len(committed) != 20:
        raise AssertionError("incomplete history")
    return model


def marker_control(engine, program, root):
    # One fixture and one byte comparator. Accept a negative result only
    # for a clean run that exposed precisely the first two uncommitted puts.
    stopped = Model()
    stopped.commands = (HERE / "fixtures/stopped.txt").read_text().splitlines()
    stopped.expected = ["."]
    matched = run(engine, program, stopped, "faults")
    scratch = root / "commit-blind"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    wal = scratch / "wal.vva"
    source = wal.read_text()
    anchor = "    Ok(good)\n"
    if source.count(anchor) != 1:
        raise AssertionError("ambiguous replay mutation")
    wal.write_text(source.replace(anchor, "    batch::apply(tree, &pending, checking)?;\n" + anchor))
    wrong = root / "wrong.vvair"
    subprocess.run([COMPILER, "ir", scratch / "main.vva", "-o", wrong], cwd=ROOT,
                   check=True, timeout=120)
    try:
        run(engine, wrong, stopped, "faults")
    except Mismatch as exc:
        if exc.expected != b".\n" or exc.actual != b"61 31\n62 32\n.\n":
            raise
    else:
        raise AssertionError("commit-blind recovery accepted")
    return matched


def loan_checks(engine, root):
    # Pin and unpin are private. Extend the cache in an isolated source
    # tree so both sides of every test exercise the actual store.
    scratch = root / "loans"
    work = scratch / "work"
    work.mkdir(parents=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    main = scratch / "main.vva"
    with main.open("a") as entry:
        entry.write("""
pub fn loans(mut work: Directory, threads: Threads, mut out: Stdout) {
    cache::loans(&mut work);
    out.write(b"five twins ok\\n");
}
""")
    cache = scratch / "cache.vva"
    base = cache.read_text() + "\n"
    lines = (HERE / "fixtures/loans.vva").read_text().splitlines(keepends=True)
    cache.write_text(base + "".join(lines))
    cmd = [COMPILER, "run", main, "--engine", engine, "--entry", "loans",
           "--grant", f"work={work}", "--grant", "out", "--grant", "threads=2"]
    passed = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, check=True, timeout=120)
    if passed.stdout != b"five twins ok\n":
        raise AssertionError(("passing twins", passed.stdout))

    # Move the invalidating operation before the final use, or give
    # both simultaneous writers the same slice. Check the actual loan.
    cases = [
        ("cache.unpin(slot);", 5, "shared", "leaf.bytes"),
        ("drop(store);", 10, "shared", "cursor.pages"),
        ("let second = cache.edit(1).unwrap();", 18, "exclusive", "first"),
        ('store.put(b"k", b"3").unwrap();', 5, "shared", "value"),
        ("write_frame(right, 5)", 45, "exclusive", "$"),
    ]
    for anchor, column, kind, holder in cases:
        changed = lines.copy()
        i, = [i for i, line in enumerate(lines) if anchor in line]
        if anchor.startswith("write_frame"):
            changed[i] = lines[i].replace("right, 5", "left, 5")
        else:
            changed[i - 1], changed[i] = changed[i], changed[i - 1]
            i -= 1
        cache.write_text(base + "".join(changed))
        bad = subprocess.run([COMPILER, "check", main], cwd=ROOT, capture_output=True,
                             text=True, timeout=120)
        number = base.count("\n") + i + 1
        site = f"cache.vva:{number}:{column}: E_BORROW "
        reason = f"conflicts with {kind} borrow held by {holder} (created at "
        if bad.returncode != 1 or not any(site in line and reason in line
                                          for line in bad.stderr.splitlines()):
            raise AssertionError((anchor, site, reason, bad.returncode, bad.stderr, bad.stdout))
    return 1


def snapshot_runs(engine, program, root):
    work = root / "snapshots"
    work.mkdir()
    tree = work / "tree"
    log = work / "wal"
    # Begin with a complete group present only in the log, followed by
    # an incomplete one. No reader should ever encounter its extra row.
    initial = [(b"", b"base"), (b"z", b"end")]
    expected_log = b"".join(transaction(1, initial))
    torn = transaction(2, [(b"ghost", b"partial")])
    log.write_bytes(expected_log + b"".join(torn)[:-1])
    keys = [bytes([0, i]) for i in range(32)]
    changes = [
        [(k, bytes([i])) for i, k in enumerate(keys[:16])],
        [(k, b"") for k in reversed(keys[16:])],
        [(b"z", None), (b"", b"new"), (keys[4], b"x"), (keys[4], b"y")],
        [(k, None) for k in keys[::2]],
        [(k, None) for k in keys[1::2]] + [(b"", None)],
        [(k, b"again") for k in reversed(keys[:20])],
        [(b"absent", None), (keys[0], b""), (b"\xff" * 23, b"v" * 24)],
        [(keys[0], None), (keys[0], b"last"), (b"", b"")],
    ]
    rows = dict(initial)
    history = [rows.copy()]
    commands = []
    for serial, group in enumerate(changes, 2):
        batch = Model()
        batch.rows = rows
        for key, value in group:
            if value is None:
                batch.delete(key)
            else:
                batch.put(key, value)
        name = f"commit-{serial}"
        (work / name).write_text("\n".join(batch.commands) + "\n")
        commands.append(f"batch {name}")
        expected_log += b"".join(transaction(serial, group))
        history.append(rows.copy())

    def session(width, batches):
        command = [COMPILER, "run", program, "--engine", engine, "--entry", "snapshots",
                   "--grant", "input", "--grant", "out", "--grant", f"work={work}",
                   "--grant", f"threads={width}"]
        script = "".join(c + "\n" for c in batches).encode()
        return subprocess.run(command, cwd=ROOT, input=script, stdout=subprocess.PIPE,
                              check=True, timeout=600).stdout

    def observe(width, batches, states):
        expected = []
        for serial, committed in states:
            m = Model()
            m.rows = committed
            m.scan()
            for reader in range(4):
                expected.append(f"reader {reader} {serial}")
                expected.extend(m.expected)
        actual = session(width, batches)
        want = ("\n".join(expected) + "\n").encode()
        if actual != want:
            pos = next((i for i, (a, b) in enumerate(zip(actual, want)) if a != b),
                       min(len(want), len(actual)))
            raise Mismatch(pos, actual, want)
        if log.read_bytes() != expected_log:
            raise AssertionError("snapshot journal or tail repair")
        image = tree.read_bytes()
        if struct.unpack_from("<I", image, 16)[0] != len(history):
            raise AssertionError("snapshot publication serial")
        return len(expected)

    # An excluded writer cannot even repair the torn tail.
    original = log.read_bytes()
    with (work / "lock").open("ab") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        denied = session(8, commands[:1])
        if denied != b"error 11 io -\n" or log.read_bytes() != original or tree.exists():
            raise AssertionError(("writer lock", denied))
    matched = 1 + observe(8, commands, enumerate(history, 1))
    image = tree.read_bytes()
    matched += observe(1, [], [(len(history), history[-1])])
    if tree.read_bytes() != image:
        raise AssertionError("read-only snapshot changed image")

    # Reopen from both the replacement image and a pre-publication stop.
    reopen = Model()
    reopen.commands.extend(["audit", "verify"])
    reopen.expected.append("ok")
    reopen.rows = history[-1]
    reopen.scan()
    matched += run(engine, program, reopen, "small", work)
    tree.unlink()
    matched += run(engine, program, reopen, "main", work)
    if tree.read_bytes() != image or log.read_bytes() != expected_log:
        raise AssertionError("snapshot and replay produced different bytes")
    return matched


def measure(engine, program, count):
    command = [COMPILER, "run", program, "--engine", engine, "--entry", "measure",
               "--grant", "input", "--grant", "out", "--grant", "clock"]
    start = time.monotonic()
    p = subprocess.run(command, cwd=ROOT, input=f"{count}\n".encode(), stdout=subprocess.PIPE,
                       check=True, timeout=7100)
    elapsed = time.monotonic() - start
    lines = p.stdout.splitlines()
    if len(lines) != 3:
        raise AssertionError(("measure output", p.stdout[:100]))
    values = {i.to_bytes(4, "big"): struct.pack("<I", i * 2654435761 & 0xffffffff)
              for i in range(count)}
    state = 1731
    gets = bytearray()
    for _ in range(count):
        state = (1664525 * state + 1013904223) & 0xffffffff
        gets.extend(values[(state % count).to_bytes(4, "big")])
    scan = b"".join(k + v for k, v in sorted(values.items()))
    if p.stdout.split(b"\n", 1)[1] != (gets.hex() + "\n" + scan.hex() + "\n").encode():
        raise AssertionError("random gets or full scan differ")
    put, get, scan = (int(t) for t in lines[0].split())
    if min(put, get, scan) <= 0:
        raise AssertionError(("nonpositive duration", lines[0]))
    print(f"{engine} n={count} put={put} get={get} scan={scan} ns, "
          f"{elapsed:.3f}s elapsed, {count * 12} bytes matched", flush=True)


def route_probe(engine):
    command = [COMPILER, "run", HERE / "fixtures/route.vva", "--engine", engine,
               "--grant", "clock", "--grant", "out"]
    p = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, check=True, timeout=1200)
    total, duration = (int(t) for t in p.stdout.split())
    expected = 0
    state = 1731
    for _ in range(100000):
        state = (1664525 * state + 1013904223) & 0xffffffff
        expected += min(8, (state % 100000) // 11111)
    if total != expected or duration <= 0:
        raise AssertionError(("route", total, expected, duration))
    print(f"{engine} 100000 routes in {duration} ns, sum {total}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", required=True, type=int, choices=range(1, 14))
    args = parser.parse_args()
    start = time.monotonic()
    n = 0
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="leafstore-") as temp:
        root = Path(temp)
        program = root / "store.vvair"
        subprocess.run([COMPILER, "ir", MAIN, "-o", program], cwd=ROOT,
                       check=True, timeout=120)
        if args.through >= 3:
            n += run(args.engine, program, split_image())
        if args.through >= 4:
            n += disk_runs(args.engine, program, root, args.through)
        if args.through >= 6:
            n += log_runs(args.engine, program, root)
        evidence = ""
        if args.through >= 7:
            n += marker_control(args.engine, program, root)
            n += run(args.engine, program, cut_history(), "faults")
            evidence = ", 161 reopens, stop 2 empty, mutant rejected with 61 31 and 62 32"
        if args.through >= 8:
            n += checkpoint_runs(args.engine, program, root)
            evidence += ", six checkpoints at 15 pages"
        if args.through >= 9:
            n += codec_runs(args.engine, program, root)
            evidence += ", three codecs"
        if args.through >= 10:
            n += verify_runs(args.engine, program, root)
            evidence += ", five page flips located"
        if args.through >= 12:
            n += loan_checks(args.engine, root)
            evidence += ", five located borrow refusals and five passing twins"
        if args.through >= 13:
            n += snapshot_runs(args.engine, program, root)
            evidence += ", 40 reader scans over nine commits, image and replay match"
        n += run(args.engine, program, workload(args.through))
        if args.through >= 11:
            route_probe(args.engine)
            measure(args.engine, program, 100000)
            evidence += ", 100000 puts, gets and scanned rows"
    print(f"{args.engine} through {args.through} complete, {n} matching lines, "
          f"{time.monotonic()-start:.3f}s{evidence}")


if __name__ == "__main__":
    main()
