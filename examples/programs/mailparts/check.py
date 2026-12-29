"""Build independent expected replies before sending any mail."""
import argparse
import json
import quopri
import base64
from email import policy
from email.parser import BytesParser
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "args", "--grant", "input", "--grant", "out"]
CT = b"Content-Type: "
TE = b"Content-Transfer-Encoding: "
CD = b"Content-Disposition: "
NL = b"\r\n"


def named(name):
    return CD + b'attachment; filename="' + name.encode() + b'"' + NL


def row(path, name, start, end, length, media="text/plain"):
    label = json.dumps(name) if name else "-"
    return f"{path} {media} {label} {start}..{end} {length}\n"


def cases(stage):
    for h, media in [(b"", "text/plain"), (b"Date: test\r\n", "text/plain"),
                     (b"cOnTent-TyPE: APPLICATION/OCTET-STREAM \r\n" +
                      TE + b"7BIT" + NL, "application/octet-stream"),
                     (b"X:" + b"x"*996 + NL, "text/plain")]:
        yield "headers", h + NL + b"body", f"headers 0..{len(h)+2} {media} 7bit\n"
    for raw, code, at in [
        (b"", "headers", 0), (b"X: y\r\n", "headers", 6),
        (b"X: y\n", "ascii", 4), (b"X: \xff", "ascii", 3),
        (b"X: x\r\n folded\r\n\r\n", "fold", 6),
        (b"bad name:\r\n", "field", 0), (b":\r\n", "field", 0),
        (CT + b"text/html" + NL*2, "type", 0),
        (TE + b"binary" + NL*2, "encoding", 0),
        (b"X:" + b"x"*997 + NL*2, "line", 998),
        (b"x"*65537, "message-size", 65536),
    ]:
        yield "headers", raw, f"error {code} {at}\n"
    for h in (CT + b"text/plain" + NL, TE + b"7bit" + NL):
        yield "headers", h + h.lower() + NL, f"error duplicate {len(h)}\n"
    if stage >= 2:
        yield from stage2()
    if stage >= 3:
        yield from stage3()
    if stage >= 4:
        yield from stage4()
    if stage >= 5:
        yield from stage5()
    if stage >= 6:
        yield from stage6()
    if stage >= 7:
        yield from stage7()
    if stage >= 8:
        yield from stage8()
    if stage >= 9:
        yield from stage9()
    if stage >= 10:
        yield from stage10()
    if stage >= 11:
        yield from stage11()
    if stage >= 13:
        yield from edges()


def stage2():
    for name, body in [("x", b""), ("../data\\test", b"Hi\r\n"), (" ", b"\t"), ("-", b"a")]:
        h = CT + b"application/octet-stream" + NL + named(name) + NL
        yield "list", h+body, row("1", name, len(h), len(h+body), len(body), "application/octet-stream")
        yield "1", h+body, body.hex()+"\n"
    yield "list", NL+b"ab", row("1", "", 2, 4, 2)
    yield "1", NL, "error attachment 0\n"
    yield "list", NL + b"A\n", "error 7bit 3\n"
    yield "list", NL + b"\0", "error 7bit 2\n"
    yield "list", named("x")*2+NL, f"error duplicate {len(named('x'))}\n"
    for bad in ["", 'a"b']:
        yield "list", named(bad)+NL, "error disposition 0\n"


def mixed(b=b"b"):
    return CT+b'multipart/mixed; boundary="'+b+b'"'+NL*2


def strip_cases():
    prefix = mixed()+b"--b"+NL+named("x")+NL
    for body in (b"X", b"X"+NL):
        mail = prefix+body+NL+b"--b--"
        yield "list", mail, row("1.1", "x", len(prefix), len(prefix+body), len(body))
        yield "1.1", mail, body.hex()+"\n"


def stage3():
    yield from strip_cases()
    first = mixed(b"B")+b"--B"+NL*2
    data = b"Ya"+NL+b"--B2"+NL
    second = first+data+NL+b"--B"+NL+named("x")+NL
    mail = second+b"--B--"+NL
    yield "list", mail, (row("1.1", "", len(first), len(first+data), len(data))
                         + row("1.2", "x", len(second), len(second), 0))
    yield "list", second, f"error close {len(second)}\n"
    yield "list", mail+b"x", f"error epilogue {len(mail)}\n"
    yield "list", mixed(b"a-"), "error boundary 0\n"
    for bad in (b"--b--", b"preamble\r\n--b\r\n\r\n--b--"):
        yield "list", mixed()+bad, f"error open {len(mixed())}\n"


def build(tree):
    # A group is a list, a leaf a (name, bytes, transfer) tuple.
    plain, rows, out = {}, [], bytearray()

    def plan(t, path):
        if isinstance(t, list):
            for i, part in enumerate(t, 1):
                plan(part, f"{path}.{i}")
        else:
            name, data, _ = t
            plain[path] = (name, len(data), data)

    def write(t, path, depth):
        if isinstance(t, list):
            tag = f"B{depth}".encode()
            out.extend(mixed(tag))
            for i, part in enumerate(t, 1):
                out.extend(b"--"+tag+NL)
                write(part, f"{path}.{i}", depth+1)
                out.extend(NL)
            out.extend(b"--"+tag+b"--")
            return
        name, size, data = plain[path]
        transfer = t[2]
        if name:
            out.extend(named(name))
        out.extend(TE+transfer+NL*2)
        start = len(out)
        if transfer == b"quoted-printable":
            data = quopri.encodestring(data, quotetabs=True).replace(b"\r\n", b"\n").replace(b"\n", NL)
        if transfer == b"base64":
            data = base64.encodebytes(data).replace(b"\n", NL).removesuffix(NL)
        out.extend(data)
        rows.append(row(path, name, start, len(out), size))

    plan(tree, "1")
    write(tree, "1", 1)
    parsed = BytesParser(policy=policy.default).parsebytes(bytes(out))
    observed = [(p.get_filename() or "", p.get_payload(decode=True))
                for p in parsed.walk() if not p.is_multipart()]
    assert observed == [(name, data) for name, _, data in plain.values()]
    return bytes(out), "".join(rows), plain


def generated(tree):
    mail, rows, plain = build(tree)
    yield "list", mail, rows
    for path, (name, _, data) in plain.items():
        if name:
            yield path, mail, data.hex()+"\n"


def stage4():
    a = ("report.txt", b"one\r\n--B12", b"7bit")
    b = ("report.txt", b"two\r\n", b"7bit")
    tree = [[a], ("", b"note", b"7bit"), [b]]
    yield from generated(tree)
    raw, _, _ = build(tree)
    for path, code in [("1","group"), ("1.1","group"), ("1.2","attachment"),
                       ("1.4","missing"), ("1.01.1","missing")]:
        yield path, raw, f"error {code} 0\n"
    inner = mixed()+b"--b"+NL
    bad = inner+mixed(b"b2")+b"--b2"+NL*2+b"message"+NL
    yield "list", bad+b"--b--", f"error parent {len(bad)}\n"
    yield "list", inner+mixed(), f"error boundary-reuse {len(inner)}\n"
    chain = b"".join(mixed(bytes([c]))+b"--"+bytes([c])+NL for c in range(65,73))
    yield "list", chain+mixed(b"i"), f"error depth {len(chain)}\n"
    crowded = mixed()+(b"--b"+NL*2)*63+b"--b"+NL
    yield "list", crowded+NL+b"--b--", f"error parts {len(crowded)}\n"


def encoded(transfer):
    return named("x")+TE+transfer+NL*2


def splits(h, body, answer):
    yield "1", h+body, answer
    for i in range(1, len(body)):
        yield f"1@{i}", h+body, answer


def stage5():
    yield from generated(("all", bytes(range(256)), b"base64"))
    h = encoded(b"base64")
    for raw in [b"", b"\x00", b"XY", b"AB\x00", b"\x00"*4, b"\xfb\xff\xef"]:
        yield from splits(h, base64.b64encode(raw), raw.hex()+"\n")
    yield from splits(h, b"Q\r\nUIA\r\n", "414200\n")
    for bad, code, at in [(b"A","quartet",0), (b"AAAAAA=","quartet",4),
                          (b"=AAA","padding",0), (b"AA=A","padding",3),
                          (b"AB==","bits",1), (b"QUL=","bits",2), (b"AA==A","after-padding",4),
                          (b"AAA!","base64",3), (b"AA A","base64",2),
                          (b"A\rX","crlf",1), (b"AAAA\n","crlf",4)]:
        yield from splits(h, bad, f"error {code} {len(h)+at}\n")


def partitions(body):
    for mask in range(1 << (len(body)-1)):
        points = [0] + [i for i in range(1, len(body)) if mask & (1 << (i-1))] + [len(body)]
        yield [b-a for a, b in zip(points, points[1:])]


def stage6():
    qp = b"quoted-printable"
    yield from generated([("note", b"hi \x00\xff" * 20, qp), ("other", b"\x00", b"base64")])
    for transfer, body, total in [(b"base64", b"QUIA", 8), (qp, b"A=\r\nB=00", 128)]:
        chunks = list(partitions(body))
        assert len(chunks) == total
        for sizes in chunks:
            yield "1@"+",".join(map(str,sizes)), encoded(transfer)+body, "414200\n"
    h = encoded(qp)
    yield from splits(h, b"=0a =ff\r\n=\r\n=", f"error escape {len(h)+12}\n")
    yield from splits(h, b"=0a =ff\r\n=\r\n=00", "0a20ff0d0a00\n")
    for data, code, p in [(b"xx=","escape",2), (b"=f","escape",0),
                          (b"=0g","hex",2), (b"=\r","crlf",1), (b"a\t","printable",1),
                          (b"=\rX","crlf",1), (b"=0\r\n","hex",2)]:
        yield from splits(h, data, f"error {code} {len(h)+p}\n")


def damaged():
    good = mixed()+b"--b"+NL+named("x")+NL+b"OK"+NL
    tail = b"--b"+NL+encoded(b"quoted-printable")
    return good, tail, NL+b"--b--"


def stage7():
    first, tail, close = damaged()
    bad = first + tail + b"xyz="
    for cmd in ("list", "1", "1.1", "1.8"):
        yield cmd, bad+close, f"error escape {len(bad)-1}\n"
    yield "list", bad, f"error close {len(bad)}\n"
    second = first + tail + b"=Q=Z"+NL
    yield "1.1", second+tail+b"=X"+close, f"error hex {len(first+tail)+1}\n"
    h = named("full")+NL
    data = (b"a"*510+NL)*16
    assert len(data) == 8192
    yield "list", h+data, row("1","full",len(h),len(h+data),8192)
    yield "1", h+data+b"x", f"error decoded-size {len(h+data)}\n"
    yield "list", h+b"X"*999, f"error line {len(h)+998}\n"


def stage8():
    tree = [("x",b"AB\0",b"base64"),[("x",b"\xff!",b"quoted-printable")],
            ("y", b"1\r\n", b"7bit"), ("z", b"", b"base64"), ("t", b"last", b"7bit")]
    for slots in range(1,5):
        for cmd, msg, answer in generated(tree):
            yield f"{cmd}|{slots}|{slots}", msg, answer
    first, tail, close = damaged()
    for data, error, pos in [(b"=F","escape",0), (b"XX=G","hex",3)]:
        yield "1.1|2|1", first+tail+data+close, f"error {error} {len(first+tail)+pos}\n"
    yield "1|5|1", NL, "error plan 0\n"


def stage9():
    for transfer, body in [(b"base64", b"QUIA"), (b"quoted-printable", b"A=\r\nB=00")]:
        mail = encoded(transfer)+body
        for p in range(1, len(body)):
            yield f"1|1|1|{p}/0/{len(body)-p}/F", mail, "414200\n"
        yield "1|1|1|999/0", mail, "error incomplete 2\n"
        yield "1|1|1|1/F", mail, "error early-finish 1\n"
    raw, listing, _ = build([("x",b"AB\0",b"base64"),("x",b"\0",b"quoted-printable"),
                             ("last",b"ok",b"7bit")])
    # Hold two slots inside a token while the third completes.
    script = "3|1|2,2,2/0,0,F/2,1,0/F,F,0"
    yield "list|"+script, raw, listing
    yield "1.2|"+script, raw, "00\n"
    empty, rows, _ = build([("empty", b"", b"base64"), ("x", b"\0", b"quoted-printable")])
    yield "list|1|1|F/1/0/2/F", empty, rows
    yield "list|1|1|0", empty, "error incomplete 1\n"
    fixture = (HERE/"fixtures/two-reports.txt").read_bytes().replace(b"\n",NL)
    yield "1.1.1|2|1", fixture, "414200\n"
    yield "1.2|2|1", fixture, "4200\n"


def stage10():
    # Same path and chunk in two messages, different message ID and bytes.
    for text, flag in [(b"old", "retain"), (b"new", "replay")]:
        yield f"1|1|1||{flag},audit", named("retry")+NL+text, text.hex()+"\n"
    mail, listing, plain = build([("a", b"12345", b"7bit"),("b", b"B\0", b"base64"),
                                  ("a", b"Z\xff", b"quoted-printable")])
    for path, (_, _, data) in plain.items():
        yield path+"|2|1||reverse,audit", mail, data.hex()+"\n"
    yield "1.1|4|1||cancel", mail, "error cancelled 2\n"
    yield "list|4|2||audit", mail, listing
    bad = mixed()+b"--b"+NL+encoded(b"quoted-printable")+b"abcdefgh="
    both = bad+b"Z"+NL+b"--b"+NL+encoded(b"base64")+b"%"+NL+b"--b--"
    # On one-byte chunks the second fails first. On whole bodies both fail
    # on pass one but the later file is delivered first.
    for n in (1, 64):
        yield f"list|2|{n}||reverse,audit", both, f"error hex {len(bad)}\n"
        yield "list|2|1", mail, listing


def stage11():
    # Complete-prefix path and the streaming path must agree on every
    # cut around the first exceptional or padded token.
    for mode, data, answer in [
        (b"base64", b"QUJD"*5+b"AA==", (b"ABC"*5+b"\0").hex()+"\n"),
        (b"quoted-printable", b"=41"*7+b"=\r\nQ", (b"A"*7+b"Q").hex()+"\n"),
        (b"7bit", b"abcdefghijklmno\r\nZ", b"abcdefghijklmno\r\nZ".hex()+"\n"),
    ]:
        for cut in (15, 16, 17, len(data)):
            yield f"1@{cut}", encoded(mode)+data, answer
    for mode, body, why, p in [
        (b"base64", b"QUJD"*5+b"AB==", "bits", 21),
        (b"quoted-printable", b"=41"*6+b"=Z1", "hex", 19),
        (b"7bit", b"a"*20+b"\0", "7bit", 20),
    ]:
        h = encoded(mode)
        yield "list", h+body, f"error {why} {len(h)+p}\n"


def edges():
    # A hard CRLF is committed at LF. The CR can itself be byte 8193.
    h = encoded(b"7bit")
    exact = (b"x"*510+NL)*16
    for body in [exact[:-1]+b"x", exact+NL, exact[:-2]+b"x"+NL]:
        if body.endswith(NL):
            yield "list|1|4096", h+body+b"\0", f"error decoded-size {len(h+body)-1}\n"
        else:
            yield "list|1|4096", h+body, f"error 7bit {len(h+body)-2}\n"
    # The first invalid symbol has priority over a later framing error.
    for transfer, body, error, pos in [
        (b"quoted-printable", b"abc\r\xff", "crlf", 3),
        (b"base64", b"A!\r", "base64", 1),
    ]:
        h = encoded(transfer)
        yield from splits(h, body, f"error {error} {len(h)+pos}\n")


def stage13():
    # A serial job and its joined twin run in separate consecutive groups
    # of frames in one process. The job order and answers must agree.
    tree = [[("report.txt", b"A\0\xff", b"base64")],
            [("report.txt", b"\x00=\x93", b"quoted-printable")],
            ("lines", b"hi\r\n", b"7bit"), ("empty", b"", b"7bit"),
            ("end", b"last", b"base64")]
    for cmd, msg, answer in generated(tree):
        yield f"{cmd}|4|2||backward,reverse,audit", msg, answer
    msg, rows, _ = build(tree)
    for flags in ("", "reverse", "backward"):
        yield "list|4|8||" + flags, msg, rows
    for path, error in [("1.1", "group"), ("1.9", "missing")]:
        yield f"{path}|3|5||backward", msg, f"error {error} 0\n"

    for transfer, body in [(b"base64", b"QUIA"), (b"quoted-printable", b"A=\r\nB=00")]:
        for split in range(1, len(body)):
            script = f"0,{split}/0,0/0,{len(body)-split}/0,F"
            yield f"1|2|1|{script}|backward", encoded(transfer)+body, "414200\n"

    # Physical slots 0, 1 and 2 hold last, second and first respectively.
    short, _, _ = build([("x", b"AB\0", b"base64"), ("x", b"\0", b"quoted-printable"),
                         ("last", b"ok", b"7bit")])
    plan = "3|1|2,2,2/F,0,0/0,1,2/0,F,F|backward,audit"
    yield "1.1|"+plan, short, "414200\n"
    yield "1.2|"+plan, short, "00\n"
    yield "1.3|3|1|2,2,2/F,0,0|backward", short, "error incomplete 2\n"

    # In each pair the same leaf must be first to deliver. Changing both
    # assignment and delivery proves the new assignment hit the correct path.
    yield "1.1|3|4||retain", short, "414200\n"
    yield "1.1|3|4||replay,backward,reverse,audit", short, "414200\n"
    yield "1.3|3|4||retain,reverse", short, "6f6b\n"
    yield "1.3|3|4||replay,backward", short, "6f6b\n"
    for flag, text in [("retain", b"old"), ("replay", b"new")]:
        yield f"1|4|1||{flag},audit,backward", named("x")+NL+text, text.hex()+"\n"

    yield "1.1|3|1||backward,cancel", short, "error cancelled 2\n"
    yield "1.2|3|1||reverse", short, "00\n"
    # Earlier file fails on the tenth byte. Second fails on byte one.
    start = mixed()+b"--b"+NL+encoded(b"quoted-printable")+b"abcdefgh="
    both = start+b"G"+NL+b"--b"+NL+encoded(b"base64")+b"%"+NL+b"--b--"
    for spec in ("2|1||backward,audit", "2|32||reverse,audit"):
        yield "list|"+spec, both, f"error hex {len(start)}\n"
        yield "1.1|"+spec, short, "414200\n"
    first, tail, close = damaged()
    bad = first+tail+b"broken="
    yield "1.1|4|1||backward,reverse", bad+close, f"error escape {len(bad)-1}\n"
    for transfer, body, code, offset in [
        (b"base64", b"QUJDQ\r\nU", "quartet", 4),
        (b"quoted-printable", b"=0", "escape", 0),
        (b"base64", b"AB==", "bits", 1),
        (b"base64", b"AB\r\n==", "bits", 1),
        (b"base64", b"QUJDAA=", "quartet", 4),
        (b"base64", b"QU?D", "base64", 2),
        (b"base64", b"Q?\n", "base64", 1),
        (b"base64", b"QQ==\r\n1", "after-padding", 6),
        (b"base64", b"QQ=X", "padding", 3),
        (b"7bit", b"X\rY", "7bit", 1),
        (b"quoted-printable", b"=0X", "hex", 2),
        (b"quoted-printable", b"=\t", "printable", 1),
        (b"quoted-printable", b"X\r\0", "crlf", 1),
    ]:
        h = encoded(transfer)
        yield "1|4|1||reverse,audit", h+body, f"error {code} {len(h)+offset}\n"
    h = encoded(b"quoted-printable")
    yield "list|2|4096||reverse", h+b"x"*997+b"=41", f"error line {len(h)+998}\n"
    yield "1.3|3|1||backward", short, "6f6b\n"


def frame(cmd, mail):
    return f"{len(mail)} {cmd}\n".encode() + mail


def verify(argv, tests):
    data = b"".join(frame(cmd, msg) for cmd, msg, _ in tests)
    want = b"".join(answer.encode() + b".\n" for _, _, answer in tests)
    assert len(data) <= 1048576
    got = subprocess.run([*argv, "batch"], input=data, stdout=subprocess.PIPE,
                         check=True, timeout=100).stdout
    if got != want:
        parts = got.split(b"\n.\n")
        for i, (cmd, mail, answer) in enumerate(tests):
            actual = parts[i] + b"\n" if i < len(parts) else None
            if actual != answer.encode():
                raise AssertionError((argv[0], i, cmd, mail[:180], answer[:180],
                                      actual and actual[:180]))
        raise AssertionError(("trailing output", got[-80:]))
    return got


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--only", choices=["corpus", "speed", "mistakes", "threads"])
    opt = parser.parse_args()
    first = {"speed": 11, "mistakes": 12, "threads": 13}
    if opt.through < first.get(opt.only, 1):
        parser.error("requested check is beyond --through")
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
        rust = Path(work) / "witness"
        if opt.only != "mistakes":
            subprocess.run(["rustc", "--edition=2021", "-O", HERE / "witness.rs",
                            "-o", rust], check=True, timeout=20)
        if opt.only in (None, "corpus"):
            tests = list(cases(opt.through))
            verify([rust], tests)
            argv = [V, "run", HERE / "main.vva", *FLAGS, "--engine", opt.engine, *GRANTS, "--"]
            verify(argv, tests)
            print("CORPUS", len(tests), "cases and Rust", flush=True)
        if opt.through >= 11 and opt.only in (None, "speed"):
            import speed
            sample = speed.workloads(frame, mixed, encoded, NL)
            speed.measure([rust, "timing"], "rust", *sample)
            timing = [V, "run", HERE/"main.vva", *FLAGS, "--engine", opt.engine,
                      "--entry", "timing", "--grant", "input", "--grant", "out", "--grant", "clock"]
            speed.measure(timing, opt.engine, *sample)
        if opt.through >= 12 and opt.only in (None, "mistakes"):
            import mistakes
            mistakes.check(V, FLAGS, opt.engine, Path(work))
        if opt.through >= 13 and opt.only in (None, "threads"):
            import threadcheck
            threadcheck.check(opt.engine, Path(work), rust, V, FLAGS, GRANTS,
                              list(stage13()), verify, build, frame, HERE)
    print("PASS", opt.engine, opt.through, opt.only or "all")


if __name__ == "__main__":
    main()
