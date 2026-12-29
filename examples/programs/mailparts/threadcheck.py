"""Check joined workers against the same ordered serial stream and Rust."""
from pathlib import Path
import re
import subprocess
import time


def sample(exe, work, width, build, frame):
    # Repeating the same job keeps the process alive across many joins.
    # Sample the executable itself. Compiler threads are outside this PID.
    chunk = bytes(range(256))*3
    mail, listing, _ = build([(f"file{i}", chunk, b"base64") for i in range(4)])
    item = frame("list|4|32||parallel,backward,reverse", mail)
    repeat = min(160, 1048576//len(item))
    source, sink = work/"batch", work/"actual"
    source.write_bytes(item*repeat)
    counts = []
    with source.open("rb") as incoming, sink.open("wb") as outgoing:
        with subprocess.Popen([exe, "batch"], stdin=incoming, stdout=outgoing) as job:
            until = time.monotonic()+20
            status = Path(f"/proc/{job.pid}/status")
            try:
                while job.poll() is None:
                    if time.monotonic() >= until:
                        raise TimeoutError("repeated batch")
                    try:
                        fields = status.read_text().splitlines()
                    except (ProcessLookupError, FileNotFoundError):
                        break
                    counts.extend(int(x.split()[1]) for x in fields if x.startswith("Threads:"))
                    time.sleep(.0005)
                assert job.wait(timeout=2) == 0
            finally:
                if job.poll() is None:
                    job.kill()
                    job.wait()
    assert sink.read_bytes() == (listing.encode()+b".\n")*repeat
    assert counts
    print("SAMPLE", width, "requests", repeat, "samples", len(counts),
          "peak", max(counts), "above one", sum(n > 1 for n in counts), flush=True)


def journals(build):
    # Handwritten physical slots, including zero-byte replies, idle and
    # paused slots. Rotate the delivery order to expose the actual routing.
    mail, _, _ = build([("x", b"AB\0", b"base64"), ("x", b"\0", b"quoted-printable"),
                        ("last", b"ok", b"7bit")])
    yield "steps|3|1|2,2,2/F,0,0/0,1,2/0,F,F|backward,rotate", mail, """0 0 1.3 0 read 0..2 2
0 1 1.2 0 read 0..2 0
0 2 1.1 0 read 0..2 0
1 1 1.2 1 pause 2
1 2 1.1 1 pause 2
1 0 1.3 1 finish 2
2 2 1.1 1 read 2..4 3
2 0 idle
2 1 1.2 1 read 2..3 1
3 0 idle
3 1 1.2 2 finish 3
3 2 1.1 2 finish 4
"""
    yield "steps|3|1||backward,cancel", mail, "error cancelled 2\n"
    yield "steps|3|1|0,0,0|backward", mail, "error incomplete 1\n"
    damaged = mail.replace(b"ok\r\n", b"\0k\r\n")
    assert damaged != mail
    yield "steps|3|2||reverse", damaged, f"error 7bit {damaged.index(bytes([0]))}\n"
    # Reset after three different errors. The second leaf has no Read at all.
    small, _, _ = build([("x", b"A", b"7bit"), ("x", b"", b"base64"),
                         ("x", b"\0", b"quoted-printable")])
    yield "steps|2|8||reverse,audit", small, """0 1 1.2 0 finish 0
0 0 1.1 0 read 0..1 1
1 1 1.3 0 read 0..3 1
1 0 1.1 1 finish 1
2 1 1.3 1 finish 3
2 0 idle
"""


def check(engine, work, rust, compiler, flags, grants, serial, verify, build, frame, here):
    traced = list(journals(build))
    joined = []
    for cmd, msg, answer in serial + traced:
        assert cmd.count("|") == 4 and "parallel" not in cmd
        separator = "" if cmd.endswith("|") else ","
        joined.append((cmd+separator+"parallel", msg, answer))
    # The whole-body Rust decoder has no per-pass journal. Check that
    # separately against the physical events written above.
    reference = verify([rust], serial + joined[:len(serial)])
    half = len(reference)//2
    assert reference[:half] == reference[half:]
    tests = serial + traced + joined
    ir = work/"mailparts.vvair"
    subprocess.run([compiler, "ir", here/"main.vva", *flags, "-o", ir],
                   check=True, timeout=25)
    code = ir.read_text()
    pairs = re.findall(r"^@[^ ]+ par$", code, re.M)
    assert pairs and 'fn "$std::slice::visit_chunks<' in code
    print("IR", len(pairs), "paired calls", pairs, flush=True)
    for width in (1, 2, 4):
        grant = [*grants, "--grant", f"threads={width}"]
        argv = [compiler, "run", ir, *flags, "--engine", engine, *grant, "--"]
        actual = verify(argv, tests)
        assert actual[:half] == reference[:half]
        assert actual[:len(actual)//2] == actual[len(actual)//2:]
        print("JOIN", engine, width, len(serial)+len(traced), "serial and", len(joined),
              "joined", len(actual), "bytes including framing", flush=True)
        if engine == "native":
            exe = work/f"mailparts-{width}"
            subprocess.run([compiler, "build", ir, *flags, *grant, "-o", exe],
                           check=True, timeout=25)
            sample(exe, work, width, build, frame)
