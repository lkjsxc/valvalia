"""Large boundary checks for the native debugger and Rust comparison."""
import tempfile
from pathlib import Path

from check import COMPILER, FLAGS, HERE, ROOT, run


def sessions():
    head = "symbols f x\n"
    # Fill all stacks. These checkpoints at K=1 exceed 4 MiB.
    frames = "".join(f"{i} 1 enter f\n"*64 for i in range(8))
    events = frames+"0 2 set x 8\n"*(4096-512)
    commands = "script\nindex 5000\nindex 1\nseek 4096\nlast 64 x\nback\nlast 64 x\n"
    yield head+events+commands, (
        "index 5000\nbad index\nstop 4096 thread 0 line 2 actor 64\n"
        "event 513 frame 64 - -> 8\nstop 4095 thread 0 line 2 actor 64\n"
        "event 513 frame 64 - -> 8\n")
    yield head+events+"0 1 return\nscript\n", "error 4098 1 events\n"
    yield head+"0 1 enter f\nscript\n  rows \n changes \n", "1 0 1 enter f\nevent 1 frame 1 - -> -\n"
    # The first command to exceed the budget replaces the entire reply.
    one = "".join(f"{i} {(i-1)//64} 1 enter f\n" for i in range(1, 513))
    n = 1048576//len(one)
    yield head+frames+"script\n"+"rows\n"*n, one*n
    yield head+frames+"script\n"+"rows\n"*(n+1), f"error {515+n} 1 output\n"
    yield head+"script\n"+"where\n"*512, "stop 0\n"*512
    yield head+"script\n"+"where\n"*513, "error 515 1 queries\n"


def inputs():
    cases = list(sessions())
    yield ("".join(src+"%%\n" for src, _ in cases).encode(),
           "".join(out+".\n" for _, out in cases).encode())
    invalid = b"error 0 0 input\n"
    yield b"\xff", invalid
    yield b"symbols".ljust(8192)+b"\nscript\nwhere\n", b"stop 0\n.\n"
    yield b"symbols".ljust(8193)+b"\nscript\nwhere\n", invalid
    yield b"symbols\nrecord 8\n"+b"deliver\n"*12497+b"script\n", b"no delivery\n"*12497+b".\n"
    yield b"symbols\nrecord 8\n"+b"deliver\n"*12498+b"script\n", invalid
    pair = b"0 1 enter f".ljust(8191)+b"\n"+b"0 2 return".ljust(8191)+b"\n"
    full = b"symbols f".ljust(8191)+b"\n"+pair*255+b"script\n"+b"where".ljust(8184)+b"\n"
    if len(full) != 4194304:
        raise ValueError("input size")
    yield full, b"stop 0\n.\n"
    yield full+b"\n", invalid


def check(tmp):
    model = tmp/"model"
    binary = tmp/"stepback"
    run(["rustc", "--edition=2021", "-O", HERE/"model.rs", "-o", model])
    run([COMPILER, "build", HERE/"main.vva", *FLAGS, "--grant", "threads=1",
         "--grant", "input", "--grant", "out", "-o", binary])
    completed = 0
    for data, want in inputs():
        for program in (model, binary):
            got = run([program], data, timeout=20)
            if got != want:
                at = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                          min(len(got), len(want)))
                raise ValueError((program.name, completed+1, at, got[at:at+100], want[at:at+100]))
        completed += 1
    if completed != 8:
        raise ValueError("missing limit cases")
    print(f"Rust and native matched {completed}/8 inputs including 7 scripted sessions")


if __name__ == "__main__":
    (ROOT/"target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"target") as name:
        check(Path(name))
