"""Verify complete stdout and two full client transcripts per socket run."""
from pathlib import Path
import shutil
from struct import pack
import sys
import tempfile

from oracle import BUILD, TEST, HERE, Scenario, demo, exercise, packet, record, run


def truncated():
    c = Scenario()
    c.publish("A", 3, TEST)
    c.publish("B", 4, BUILD)
    part = pack("<IQ", 5, 8) + b"half"
    c.receive("A", packet(0, part), b"pending A 16\n")
    c.inspect("A")
    c.fault("A", b"", "FrameEof", 16)
    c.inspect("A")
    c.select("B")
    c.send(b"more\n")
    c.publish("B", 6, TEST)
    c.detach("B")
    c.inspect("B")
    c.command("receive B", b"error B Closed 0\n")
    c.command("send-hex ff", b"error B Closed 0\n")
    return c


def oversized():
    c = Scenario()
    c.publish("B", 0, BUILD)
    c.fault("B", packet(0, pack("<IQ", 1, 131073)), "FrameSize", 4)
    c.inspect("B")
    c.send(b"ok")
    c.publish("A", 2, TEST)
    c.fault("A", pack("<II", 0, 4089), "BodySize", 8 + 12 + len(TEST) + 4)
    c.inspect("A")
    return c


def short_reads():
    c = Scenario()
    c.publish("A", 0, BUILD)
    c.fault("A", pack("<II", 0, 15) + b"xx", "BodyEof", 20 + len(BUILD) + 10)
    c.inspect("A")
    c.publish("B", 3, b"")
    c.inspect("B")
    c.fault("B", b"\x04\0\0", "HeaderEof", 23)
    c.inspect("B")
    return c


def invalid():
    c = Scenario()
    c.publish("A", 0, BUILD)
    first = pack("<IQ", 1, 4) + b"ok\xe2"
    c.receive("A", packet(0, first), b"pending A 15\n")
    c.fault("A", packet(0, b"!"), "Utf8", 14)
    c.inspect("A")
    c.publish("B", 1, TEST)
    c.fault("B", packet(0, pack("<IQ", 0, 1) + b"xy"), "FrameTail", 13)
    c.inspect("B")
    return c


def interrupted():
    c = Scenario()
    c.publish("B", 1, TEST)
    c.receive("B", packet(0, b"abc"), b"pending B 3\n")
    c.exit("B", 0xffffffff, b"error B FrameEof 3\n")
    c.inspect("B")
    c.send(b"live")
    c.fault("A", pack("<II", 4, 0), "ExitSize", 4)
    return c


def bounds():
    c = Scenario()
    for line, why in [
        ("focus C", "Session 6"), ("resize A 0 3", "Dimension 9"),
        ("resize A 1 65536", "Dimension 15"), ("send-hex 1", "Hex 10"),
        ("send-hex g0", "Hex 9"), ("send-hex " + "01" * 4089, "Long 8185"),
        ("", "Verb 0"),
    ]:
        c.command(line, record(f"script {len(c.script) + 1} {why}"))
    c.send(bytes(4088))
    c.resize("B", 65535, 1)
    c.detach("B")
    data = b"a\x00\nb" * 32768
    c.publish("A", 0xffffffff, data, range(4088, 12 + len(data), 4088))
    c.inspect("A")
    while len(c.script) < 127:
        c.inspect("B")
    c.send(b"128")
    c.command("send-hex 00", b"script 129 Limit 0\n")
    return c


def wrong_copy(directory):
    for path in HERE.glob("*.vva"):
        shutil.copy(path, directory)
    file = directory / "router.vva"
    text = file.read_text()
    target = "let reply = origin;"
    assert text.count(target) == 1
    file.write_text(text.replace(target, "let reply = self.focus;"))


def check(engine):
    cases = [demo, truncated, oversized, short_reads, invalid, interrupted, bounds]
    total = len(cases) + 2
    completed = records = transcripts = 0
    state = "failed"
    reason = "incomplete comparison"
    try:
        run(engine, HERE / "fragments.vva")
        completed += 1
        print(engine, "fragment widths 1..8 passed", flush=True)
        for build in cases + [demo]:
            case = build()
            if completed == len(cases) + 1:
                with tempfile.TemporaryDirectory(dir="target") as directory:
                    wrong_copy(Path(directory))
                    exercise(case, engine, Path(directory), wrong=True)
                name = "wrong routing"
            else:
                exercise(case, engine)
                name = build.__name__
            completed += 1
            records += len(case.records)
            transcripts += 2
            print(engine, name, len(case.records), "responses, 2 transcripts", flush=True)
        assert completed == total
        state, reason = "complete", "all fixtures and the predicted routing difference matched"
    except Exception as exc:
        reason = str(exc) or type(exc).__name__
        raise
    finally:
        print(f"{engine} {state} expected={total} completed={completed} "
              f"responses={records} transcripts={transcripts} reason={reason}", flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in (["native"], ["interpreter"]):
        raise SystemExit("usage: python3 -B check.py interpreter|native")
    check(sys.argv[1])
