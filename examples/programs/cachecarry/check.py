"""Run from the repository root. Only disposable numeric loopback peers."""
import argparse
from functools import partial
import shutil
import sys

from demo import demo
from fixture import HERE, OK, bulk, command, gets, pack, prepare, replies, request, same, unpack


def failure(reason, acknowledged=(), uncertain=None):
    pending = "None" if uncertain is None else f"Some({uncertain})"
    return f"error {reason}\nacknowledged {list(acknowledged)} uncertain {pending}\n".encode()


def scratch(f, name):
    path = f.work / name
    path.mkdir()
    for file in HERE.glob("*.vva"):
        shutil.copyfile(file, path / file.name)
    return path


def edit(path, old, new):
    source = path.read_text()
    same(source.count(old), 1)
    path.write_text(source.replace(old, new))


def authority(f):
    f.invoke(None, ["capture", "a"], client=HERE / "main.vva",
             error=b"E_ENTRY missing --grant peer\n")
    path = scratch(f, "effect")
    main = path / "main.vva"
    main.write_text("""mod error;
mod manifest;
pub fn main(mut peer: Connector) {
    let mut file = peer.connect().unwrap();
    let _ = manifest::validate(b"CCM", &mut file);
}
""")
    reader = path / "manifest.vva"
    edit(reader, "validate<'a>(bytes: &'a [u8])", "validate<'a>(bytes: &'a [u8], file: &mut File)")
    edit(reader, "#[authority()]", """fn leak(file: &mut File, data: &[u8]) {
    let _ = file.write(data);
}

#[authority()]""")
    edit(reader, "    if bytes.len() > MAX_BYTES", "    leak(file, bytes);\n    if bytes.len() > MAX_BYTES")
    rc, out, err = command(f.compiler, "check", main)
    same((rc, out), (1, b""))
    if b"E_AUTHORITY" not in err or b"file_write" not in err or b"manifest::validate -> manifest::leak" not in err:
        raise AssertionError(err)
    edit(reader, "#[authority()]", "#[authority(file_write)]")
    same(command(f.compiler, "check", main), (0, b"", b""))


def fragments(f):
    path = scratch(f, "fragments")
    main = path / "main.vva"
    modules = main.read_text().split("use error::")[0]
    main.write_text(modules + "use error::{Issue, Stage};\n" + (path / "fragments.vva").read_text())
    wire = bulk(None) + bulk(b"") + bulk(b"123\0\r\n\xff789") + OK
    same(command(*f.run(main), "--grant", "out"),
         (0, f"{len(wire)-1} splits and one short write\n".encode(), b""))


def capture(f, rows, client=None):
    keys = [key for key, _ in rows]
    wire = replies(keys, dict(rows))
    cuts = [0, 2, 4, 11, 13, 14, 16, 21]
    cuts = [i for i in cuts if i < len(wire) - 1] + [len(wire) - 1, len(wire)]
    chunks = [wire[a:b] for a, b in zip(cuts, cuts[1:])]
    return f.exchange([(gets(keys), chunks)], ["capture", *reversed(keys)], client=client)


def restore(f, data, expected):
    rows = unpack(data)
    keys = [key for key, _ in rows]
    exchanges = [(gets(keys), None)]
    for key, value in expected:
        exchanges.append((request(b"SET", key, value), None))
    exchanges.append((gets(keys), None))
    target = {}
    same(f.exchange(exchanges, ["restore"], data, target=target), b"")
    same(target, {k: v for k, v in rows if v is not None})
    return target


def null_control(f):
    rows = [(b"a", None), (b"b", b"")]
    path = scratch(f, "mutant")
    edit(path / "decode.vva", "None => return Ok(None),", "None => return Ok(Some(Vec::new())),")
    mutant = f.ir(path / "main.vva", "mutant")
    for client, expected, writes in (
        (f.client, rows, rows[1:]),
        (mutant, [(b"a", b""), (b"b", b"")], [(b"a", b""), (b"b", b"")]),
    ):
        data = capture(f, rows, client)
        same(data, pack(expected))
        same(unpack(data), expected)
        # Feed both captures to the identical, unmodified restore program.
        target = restore(f, data, writes)
        same(target.get(b"a"), expected[0][1])
        print("mutant" if client == mutant else "original", "SET", list(target),
              "GET a", bulk(target.get(b"a")), flush=True)


def binary(f):
    rows = [(b"a", None), (b"b", b""), (b"c", b"\x00\r\n\xff" * 4),
            (b"line\r\n", b"same"), ("朝".encode(), b"bytes")]
    data = capture(f, rows)
    same(data, pack(rows))
    same(unpack(data), rows)
    same(restore(f, data, rows[1:]), dict(rows[1:]))
    keys = list(dict(rows))
    other = {b"a": b"", b"c": b"a" * 16, b"line\r\n": b"same", "朝".encode(): b"x"}
    diff = f.exchange([(gets(keys), [replies(keys, other)])], ["compare"], data)
    same(diff, b"added 0 - 0 61\nremoved 1 0 - 62\nchanged 2 16 16 63\nchanged 4 5 1 e69c9d\n")


def limits(f):
    rows = [(f"{i:02}".encode() + b"x" * 62, bytes(range(256)) * 16) for i in range(32)]
    data = capture(f, rows)
    same(data, pack(rows))
    same(unpack(data), rows)
    same(restore(f, data, rows), dict(rows))


def invalid():
    record = [(b"a", b"one"), (b"b", b"two")]
    data = pack(record)
    for args, reason in [
        ([], "Count"), ([b"a", b"a"], "Duplicate(0)"), ([b""], "Name"),
        ([b"x" * 65], "Name"), ([b"\xff"], "Name"), (list(map(str, range(33))), "Count"),
    ]:
        index = int(reason.startswith("Duplicate"))
        yield ["capture", *args], b"", f"Args {index} {reason}"
    for bad, reason in [
        (data[:-1], "1 Truncated"), (data + b"x", "2 Trailing"),
        (data[:3] + b"\x02" + data[4:], "0 Version"), (b"", "0 Version"),
        (pack([]), "0 Count"), (pack(record * 17), "0 Count"),
        (pack(record[::-1]), "1 Order"), (pack(record[:1] * 2), "1 Order"),
        (pack([(b"\xff", None)]), "0 Name"), (pack([(b"", b"")]), "0 Name"),
        (pack([(b"x" * 65, b"")]), "0 Name"), (pack([(b"x", b"x" * 4097)]), "0 Size"),
        (data[:6] + b"\x00" + data[7:], "0 Tag"), (data[:6] + b"\x02" + data[7:], "0 Tag"),
        (data.ljust(163840, b"x"), "2 Trailing"),
    ]:
        yield ["restore"], bad, "Manifest " + reason
    yield ["restore"], data.ljust(163841, b"x"), "Input 0 Size"
    yield ["compare"], data[:-1], "Manifest 1 Truncated"


def interrupted():
    rows = [(b"a", b"1"), (b"b", None), (b"c", b"")]
    keys = list(dict(rows))
    batch = gets(keys)
    empty = replies(keys, {})
    preflight = (batch, [empty])
    first = (request(b"SET", b"a", b"1"), [OK])
    last = request(b"SET", b"c", b"")
    data = pack(rows)
    for index in range(3):
        occupied = replies(keys, {keys[index]: b""})
        yield [(batch, [occupied])], data, failure(f"Preflight {index} Occupied")
    yield [(batch, [empty[:-1]])], data, failure("Preflight 2 Truncated")
    yield [preflight, first, (last, [])], data, failure("Set 2 Truncated", [0], 2)
    yield [preflight, first, (last, [b"+OK\r"])], data, failure("Set 2 Truncated", [0], 2)
    yield [preflight, first, (last, [b"-ERR\r\n"])], data, failure("Set 2 Protocol", [0], 2)
    writes = [preflight, first, (last, [OK])]
    yield writes + [(batch, [empty])], data, failure("Verify 0 Mismatch", [0, 2])
    yield writes + [(batch, [bulk(b"1")])], data, failure("Verify 1 Truncated", [0, 2])


def manifest_keys(f):
    # Embedded NUL is expressible in a manifest even though argv cannot carry it.
    rows = [(b"a\0b", b"\0"), (b"x", None)]
    same(restore(f, pack(rows), rows[:1]), {b"a\0b": b"\0"})
    same(restore(f, pack([(b"a", None)]), []), {})


def refusal(exchanges, args, data, error, f):
    f.exchange(exchanges, args, data, error=error)


def cases():
    for check in (authority, fragments, null_control, binary, limits, manifest_keys, demo):
        yield check.__name__, check
    for args, data, reason in invalid():
        yield reason, partial(refusal, None, args, data, failure(reason))
    for exchanges, data, error in interrupted():
        yield error.splitlines()[0].decode(), partial(refusal, exchanges, ["restore"], data, error)
    for wire, reason in [
        (b"$-2\r\n", "Protocol"), (b"$00\r\n\r\n", "Protocol"),
        (b"$4097\r\n", "Size"), (b"$3\r\nab", "Truncated"),
        (b"$2\r\nab\n\n", "Protocol"), (b"+OK\r\n", "Protocol"),
    ]:
        yield repr(wire), partial(refusal, [(gets([b"a"]), [wire])], ["capture", "a"], b"",
                                  failure("Capture 0 " + reason))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    engine = parser.parse_args().engine
    suite = list(cases())
    expected = len(suite)
    completed = 0
    name = "prepare"
    try:
        with prepare(engine) as fixture:
            for name, check in suite:
                check(fixture)
                completed += 1
        same(completed, expected)
    except Exception as error:
        sys.exit(f"{engine} failed {completed}/{expected} at {name}, {error}")
    print(f"{engine} complete {completed}/{expected} cases")
