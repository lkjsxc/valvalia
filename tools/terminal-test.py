"""Observe kernel state from a private Linux PTY, never the caller's terminal."""
import fcntl
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios as t
import time

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(sys.argv[1]).resolve()
SOURCE = ROOT / "tests/fixtures/authority/terminal.vva"
GRANTS = ["--grant", "tty", "--grant", "input", "--grant", "output", "--grant", "errors"]


def invoke(*args, refusal=None):
    flags = [] if "--store" in args else ["--no-store"]
    result = subprocess.run([COMPILER, *args, *flags], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=120)
    if refusal is None:
        if result.returncode:
            raise ValueError((args, result.returncode, result.stderr[:1000]))
    elif result.returncode != 1 or refusal not in result.stderr:
        raise ValueError((args, refusal, result.returncode, result.stderr[:1000]))
    return result.stdout


def size(fd, columns, rows):
    fcntl.ioctl(fd, t.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


def expect(fd, marker):
    deadline = time.monotonic() + 45
    got = b""
    while len(got) < len(marker):
        if not select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError((marker, got))
        block = os.read(fd.fileno(), 4096)
        if not block:
            raise EOFError((got, marker))
        got += block
        if not marker.startswith(got):
            raise ValueError((marker, got))


def verify_raw(fd, saved):
    want = saved.copy()
    want[6] = saved[6].copy()
    want[0] &= ~(t.IGNBRK | t.BRKINT | t.PARMRK | t.ISTRIP | t.INLCR | t.IGNCR | t.ICRNL | t.IXON)
    want[1] &= ~t.OPOST
    want[2] = (want[2] & ~(t.CSIZE | t.PARENB)) | t.CS8
    want[3] &= ~(t.ECHO | t.ECHONL | t.ICANON | t.ISIG | t.IEXTEN)
    want[6][t.VMIN], want[6][t.VTIME] = 1, 0
    actual = t.tcgetattr(fd)
    if actual != want:
        raise ValueError(("raw settings", actual, want))


def session(command, trap):
    master, slave = pty.openpty()
    try:
        size(slave, 257, 63)
        mode = t.tcgetattr(slave)
        mode[0] |= t.BRKINT | t.ISTRIP | t.IXON | t.PARMRK
        mode[3] |= t.ECHONL
        mode[6][t.VMIN], mode[6][t.VTIME] = 4, 7
        t.tcsetattr(slave, t.TCSANOW, mode)
        saved = t.tcgetattr(slave)
        with subprocess.Popen(command, stdin=slave, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            try:
                expect(process.stdout, b"raw")
                verify_raw(slave, saved)
                size(slave, 65535, 40000)
                os.write(master, b"\x03")
                expect(process.stdout, b"cooked")
                if t.tcgetattr(slave) != saved:
                    raise ValueError("scope did not restore the saved settings")
                os.write(master, b"\n")
                expect(process.stdout, b"unguarded")
                verify_raw(slave, saved)
                os.write(master, b"x" if trap else b"q")
                out, err = process.communicate(timeout=45)
                if process.returncode != int(trap) or out or (b"terminal trap" not in err if trap else err):
                    raise ValueError((command, process.returncode, out[:300], err[:500]))
                if t.tcgetattr(slave) != saved:
                    raise ValueError("host did not restore the saved settings")
            except BaseException:
                process.kill()
                _, err = process.communicate()
                if err:
                    print(err[:500], file=sys.stderr)
                raise
    finally:
        os.close(slave)
        os.close(master)


def boundaries(tmp, ir):
    authority = invoke("authority", ir)
    for text in [b"tty: Terminal (--grant tty)", b"terminal_raw", b"terminal_restore",
                 b"terminal_wait", b"terminal_size"]:
        if text not in authority:
            raise ValueError((text, authority[:1000]))
    for grants in [GRANTS[2:], [*GRANTS, "--grant", "tty"], ["--grant", "tty=0", *GRANTS[2:]]]:
        invoke("build", ir, *grants, "-o", tmp / "forbidden", refusal=b"E_ENTRY")
        invoke("run", ir, "--engine", "interpreter", *grants, refusal=b"E_ENTRY")
    duplicate = tmp / "duplicate.vva"
    duplicate.write_text("pub fn main(a: Terminal, b: Terminal) {}\n")
    invoke("build", duplicate, "--grant", "a", "--grant", "b", "-o", tmp / "forbidden",
           refusal=b"E_ENTRY")
    if (tmp / "forbidden").exists():
        raise ValueError("published a malformed grant list")
    # A complete valid IR neighbor for each operation. Change only the receiver
    # type while preserving the borrow, body and result at the numeric site.
    probe = tmp / "probe.vvair"
    for operation in ("raw", "restore", "size", "wait"):
        duration = "@1 int 2 0\n" if operation == "wait" else ""
        timeout = " 2" if operation == "wait" else ""
        good = f'''valvalia-ir 1
type "()" unit
type "bool" bool
type "i32" int 32 signed
type "i64" int 64 signed
type "usize" int 64 unsigned
type "u8" int 8 unsigned
type "f64" f64
type "Terminal" terminal
type "&mut Terminal" ref mut 7
fn "main" 1 3
local "tty" 7 mut
local "borrow" 8 let
local "duration" 4 let
local "result" 3 let
{duration}@2 borrow 1 mut 0
@3 intrinsic 3 "terminal_{operation}" 1{timeout}
@4 drop 0
@5 return 3
endfn
'''
        probe.write_text(good)
        invoke("check", probe)
        bad = [good.replace('"Terminal" terminal', f'"Terminal" {kind}')
               for kind in ("stdin", "file", "world")]
        bad.append(good.replace("ref mut", "ref shared").replace("borrow 1 mut", "borrow 1 shared"))
        if operation == "wait":
            bad.append(good.replace('"duration" 4', '"duration" 3'))
            bad.append(good.replace('"terminal_wait" 1 2', '"terminal_wait" 1'))
        for mutation in bad:
            probe.write_text(mutation)
            invoke("check", probe, refusal=b"invalid intrinsic or signature")


def units(tmp):
    # Fresh, unshared test store. Keep its key outside both read grants.
    source = tmp / "source"
    store = tmp / "store"
    key = tmp / "test-key"
    source.mkdir()
    store.mkdir()
    with open(key, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
        stream.write(os.urandom(32))
    (source / "child.vva").write_text("pub fn child(tty: Terminal) {}\n")
    invoke("build-child", "child.vva", "--entry", "child", "--source-dir", source,
           "--library-dir", ROOT / "library", "--image-key", key, "-o", tmp / "child",
           refusal=b"E_CHILD_IMAGE")
    if (tmp / "child").exists() or (tmp / "child.admission").exists():
        raise ValueError("child transfer published")
    (source / "units.vva").write_text(
        'const UNITS: &[&str] = &["mode=mode.vva", "app=app.vva"];\n'
        'const DEPENDS: &[&str] = &["app=mode"];\n'
        'const ENTRY: &str = "app::main";\n')
    (source / "mode.vva").write_text(
        "pub fn begin(tty: &mut Terminal) -> i64 { tty.__valvalia_raw() }\n")
    app = SOURCE.read_text()
    site = "assert_eq!(tty.__valvalia_raw(), 0i64);"
    if app.count(site) != 1:
        raise ValueError("lost the unguarded raw call")
    (source / "app.vva").write_text(app.replace(site, "assert_eq!(crate::mode::begin(&mut tty), 0i64);"))
    for label in ("cold", "warm"):
        invoke("build-units", "units.vva", "--source-dir", source,
               "--library-dir", ROOT / "library", "--store", store, "--store-key", key,
               *GRANTS, "-o", tmp / label)
    if (tmp / "cold").read_bytes() != (tmp / "warm").read_bytes():
        raise ValueError("unit rebuild differs")
    session([tmp / "warm"], True)


def main(tmp, passed):
    ir = tmp / "terminal.vvair"
    native = tmp / "terminal"
    invoke("ir", SOURCE, "--library-dir", ROOT / "library", "-o", ir)
    boundaries(tmp, ir)
    passed.append("authority and IR")
    invoke("build", ir, *GRANTS, "-o", native)
    for name, command in [
        ("native ELF", [native]),
        ("interpreter", [COMPILER, "run", ir, "--no-store", "--engine", "interpreter", *GRANTS]),
    ]:
        pipe = subprocess.run(command, input=b"", capture_output=True, timeout=45)
        if pipe.returncode or pipe.stdout != b"ENOTTY" or pipe.stderr:
            raise ValueError((name, pipe))
        passed.append(name + " pipe")
        session(command, False)
        passed.append(name + " return")
        session(command, True)
        passed.append(name + " trap")
        print("ok", name, "terminal grant, readiness, resize, scope, return and trap")
    units(tmp)
    passed.append("refused child and cold/warm units")
    print("ok terminal child transfer refused, identical cold/warm units and trap cleanup")


if __name__ == "__main__":
    os.chdir(ROOT)
    (ROOT / "target").mkdir(exist_ok=True)
    passed = []
    try:
        with tempfile.TemporaryDirectory(dir=ROOT / "target") as directory:
            main(Path(directory), passed)
        if len(passed) != 8:
            raise ValueError("incomplete coverage")
    except Exception as error:
        print(f"terminal failed after {len(passed)}/8 groups ({passed}) with {error}", file=sys.stderr)
        raise
    print("terminal complete, 8/8 groups covering authority, IR, both engines, pipes, PTYs, children and units")
