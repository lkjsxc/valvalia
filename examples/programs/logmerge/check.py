"""Cumulative exact-output checks. Use a single framed stdin per engine."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import sys
from oracle import single, schedules, script, replay

HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[2] / "target" / "logmerge"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def cases(stage):
    fixtures = HERE / "fixtures"
    yield "raw", (fixtures / "raw.in").read_bytes(), (fixtures / "raw.out").read_bytes()
    if stage >= 2:
        for data in (b"7 W space  here\n08 I x\n", b"1 I ok\n2 Z bad\n"):
            for cut in range(len(data)+1):
                yield single(f"cut {cut}", [data[:cut], b"", data[cut:]])
        yield single("fragment", [b"1 E oops"])

    if stage >= 3:
        yield single("trace", [b"1 E boom\n  at ", b"x\n   at", b" y\n2 I ok\n3 W z\n"])
        yield single("orphan", [b"  lost\n"])
        yield single("blank", [b"1 I ok\n\n"])
        yield single("bad trace", [b"1 I ok\n \t\n"])

    if stage >= 4:
        yield single("at mark", [b"@ 7\n9 I hi\n@ 7\n", b"7 E late\n@ 10\n"])
        for bad in (b"@ 6\n", b"6 E late\n", b" x\n", b"@ -1\n"):
            yield single("after mark", [b"9 I hi\n@ 7\n", bad])

    if stage >= 5:
        for i, steps in enumerate(schedules()):
            yield f"schedule {i}", script(steps), replay(steps)
        yield "pipe", (fixtures / "pipe.in").read_bytes(), (fixtures / "pipe.out").read_bytes()

    if stage >= 6:
        steps = [(b"7 W b\n3 E a\n", b"5 I c\n@ 9\n"), (None, None),
                 ("-", "-"), ("-", "-")]
        for k in (1, 3, 100):
            yield f"K={k}", script(steps, limit=k), replay(steps, k)

    if stage >= 7:
        for i, steps in enumerate(schedules()):
            yield f"heap {i}", script(steps, "heap"), replay(steps)
        steps = [(b"1 I a\n1 I b\n5 E c\n", b"2 W d\n3 W e\n"),
                 (None, None), ("-", "-"), ("-", "-")]
        for mode in ("sort", "heap"):
            yield mode, script(steps, mode, 2), replay(steps, 2)

    if stage >= 8:
        batch = tuple(f"{10*j+1} E x\n{10*j} I y\n".encode() for j in range(4))
        steps = [batch, (None,)*4] + [("-",)*4]*3
        yield "four full batches", script(steps, "trace", 2), replay(steps, 2, True)
        for i, steps in enumerate(schedules()):
            yield f"trace {i}", script(steps, "trace", 2), replay(steps, 2, True)

    if stage >= 9:
        for name, steps in errors():
            for mode in ("sort", "heap", "trace"):
                yield f"{mode} {name}", script(steps, mode, 2), replay(steps, 2, mode == "trace")
        yield "bad hex", b"heap 1 2 2\n+gg !\n", b"script hex\n"
        yield "odd hex", b"heap 1 2 2\n! +0\n", b"script hex\n"
        yield "arity", b"sort 1 2 2\n!\n", b"script arity\n"
        yield "garbage", b"trace 1 2 2\n! bad\n", b"script command\n"
        yield "strict", script(STRICT, "heap", 2), replay(STRICT, 2)

    if stage >= 10:
        logs = [b"17 E last\n  at build\n", b"1 I start\n0 W late\n@ 8\n8 I end\n"]
        for cut in (0, 3, 9, 14):
            a, b = logs
            steps = [(a[:cut], "-"), (a[cut:], b[:cut]), (None, b[cut:]), ("-", None)]
            for k in (1, 2, 8):
                for mode in ("sort", "heap", "trace", "stats"):
                    yield f"finish {cut} {k} {mode}", script(steps, mode, k), replay(
                        steps, k, mode == "trace", mode == "stats")
        steps = [(f"{i} I x\n@ {i+1}\n".encode(), "-") for i in range(12)] + [(None, None)]
        yield "silent", script(steps, "stats", 1), replay(steps, 1, stats=True)

    if stage >= 13:
        line = b"0 W " + b"x"*4091 + b"\n"
        yield single("max line", [line[:-1], line[-1:]])
        yield single("long line", [line[:-1], b"x\n"])
        yield "total overflow", b"raw 17\n" + line*16 + b"1 E x\n", b"error 0 65536 total\n"
        yield single("missing level", [b"7\n"])
        yield "zero limit", b"team 0 2 0\n", b"script header\n"


STRICT = [(b"@ 7\n", b"7 E b\n@ 7\n"), (b"7 E a\n@ 8\n", b"@ 8\n"), (None, None)]


def errors():
    yield "bad end", [(b"1 E hold\n@ 2\n", b"@ 0\n2 I frag"), (b"@ 3\n", None)]
    yield "reverse", [(b"1 E ok\n@ 2\n", b"@ 2\n"), (b"2 I valid\n3 X z\n\n", b"\n")]
    yield "data after end", [(None, b"3 W x\n"), (b"0 E invalid\n", None)]
    yield "end twice", [(None, "-"), (None, None)]
    yield "missing end", [(b"1 E x\n@ 2\n", None)]
    yield "abort before publish", [(b"@ 1\n", b"3 W x\n@ 4\n"), (b"@ 4\n", b"2 E late\n")]


def mutation(engine):
    import shutil
    scratch = TARGET / "inclusive"
    scratch.mkdir(exist_ok=True)
    for src in HERE.glob("*.vva"):
        shutil.copy(src, scratch)
    path = scratch / "queue.vva"
    old = path.read_text()
    assert old.count("if row.tick < low {") == 1
    path.write_text(old.replace("if row.tick < low {", "if row.tick <= low {"))
    data = script(STRICT, "heap", 2)
    expected = replay(STRICT, 2)
    for folder in (HERE, scratch):
        actual = run([V, "run", folder / "main.vva", *FLAGS, "--engine", engine, *GRANTS], data)
        print(folder.name, engine, actual.decode().strip(), sep="\n")
        if folder == HERE:
            assert actual == expected
        else:
            assert actual != expected
            assert actual == (b"7 1 0 37204520620a\nstep 0 1\n7 0 0 37204520610a\n"
                              b"step 1 1\nstep 2 0\ndone\n")
    print("strict control and exact early b rejection 2/2 complete")


def pipe_test(binary, joined=False):
    import select
    fixture = HERE / "fixtures"
    header, first, rest = (fixture / "pipe.in").read_bytes().splitlines(keepends=True)
    if joined:
        header = header.replace(b"sort ", b"team ")
    answer = (fixture / "pipe.out").read_bytes()
    prefix = b"".join(answer.splitlines(keepends=True)[:2])
    proc = sp.Popen([binary], stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0)
    try:
        proc.stdin.write(header+first)
        got = b""
        while len(got) < len(prefix):
            assert select.select([proc.stdout], [], [], 3)[0], "step withheld"
            chunk = proc.stdout.read(len(prefix)-len(got))
            assert chunk, "early exit"
            got += chunk
        assert got == prefix, got
        assert got + proc.communicate(rest, timeout=4)[0] == answer
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def run(command, data=b"", limit=40):
    p = sp.run(command, input=data, stdout=sp.PIPE, timeout=limit)
    p.check_returncode()
    return p.stdout


def compare(command, tests):
    got = run(command, b"".join(x for _, x, _ in tests), limit=160)
    pos = 0
    for name, _, answer in tests:
        section = got[pos:pos+len(answer)]
        if section != answer:
            at = next((i for i, (a,b) in enumerate(zip(section, answer)) if a != b),
                      len(section))
            raise AssertionError((name, at, section[at:at+100], answer[at:at+100]))
        pos += len(answer)
    assert pos == len(got), got[pos:pos+80]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--mutation", action="store_true")
    args = parser.parse_args()
    TARGET.mkdir(exist_ok=True, parents=True)
    if args.mutation:
        return mutation(args.engine)
    tests = list(cases(args.through))
    rust = TARGET / "witness"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    compare([rust], tests)
    ir = TARGET / "logmerge.vvair"
    run([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
    command = [V, "run", ir, *FLAGS, "--engine", args.engine, *GRANTS]
    compare(command, tests)
    if args.through >= 5 and args.engine == "native":
        binary = TARGET / "native"
        run([V, "build", ir, *FLAGS, *GRANTS, "-o", binary])
        pipe_test(binary)
        command = [binary]
    if args.through >= 13:
        import teams
        joined = list(teams.joined_cases(tests))
        compare([rust], joined)
        teams.check(args.engine, V, ir, FLAGS, GRANTS, joined, compare, run, TARGET, pipe_test)
    if args.through >= 12:
        import safety
        safety.check(args.engine, V, FLAGS, HERE, TARGET, run)
    if args.through >= 11:
        from speed import measure
        measure(command, args.engine)
        if args.engine == "native":
            measure([rust], "rust")
    print(f"through {args.through} {args.engine} + Rust {len(tests)}/{len(tests)} complete")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"failed: {exc}", file=sys.stderr)
        raise
