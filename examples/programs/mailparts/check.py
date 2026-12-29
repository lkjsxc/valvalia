"""Build independent expected replies before sending any mail."""
import argparse
import json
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


def cases_end():
    pass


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


def frame(cmd, mail):
    return f"{len(mail)} {cmd}\n".encode() + mail


def verify(argv, tests):
    data = b"".join(frame(cmd, msg) for cmd, msg, _ in tests)
    want = b"".join(answer.encode() + b".\n" for _, _, answer in tests)
    assert len(data) <= 1048576
    got = subprocess.run([*argv, "batch"], input=data, stdout=subprocess.PIPE,
                         check=True, timeout=40).stdout
    if got != want:
        parts = got.split(b"\n.\n")
        for i, (cmd, mail, answer) in enumerate(tests):
            actual = parts[i] + b"\n" if i < len(parts) else None
            if actual != answer.encode():
                raise AssertionError((argv[0], i, cmd, mail[:180], answer[:180],
                                      actual and actual[:180]))
        raise AssertionError(("trailing output", got[-80:]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    opt = parser.parse_args()
    tests = list(cases(opt.through))
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
        rust = Path(work) / "witness"
        subprocess.run(["rustc", "--edition=2021", "-O", HERE / "witness.rs",
                        "-o", rust], check=True, timeout=20)
        verify([rust], tests)
        argv = [V, "run", HERE / "main.vva", *FLAGS, "--engine", opt.engine, *GRANTS, "--"]
        verify(argv, tests)
    print("PASS", opt.engine, opt.through, len(tests), "cases and Rust")


if __name__ == "__main__":
    main()
