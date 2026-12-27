from pathlib import Path
from tempfile import TemporaryDirectory

from plan_check import exhaustive
from season_check import SOURCE, compare


def duet(target, run):
    cases = ["11 52 00 2 128 512 ?? ??", "11 52 00 1 128 512 ? ?",
             "55 522 522 1 128 512 ? ?", "11 52 00 3 128 512 ??? ?00",
             "44 77 52 2 128 512 00 ??", "11 522 000 1 128 512 6 ?"]
    edges = 0
    expected = []
    for args in cases:
        answer, _, n = exhaustive("plan " + args)
        expected.append("none" if answer.startswith("none ") else answer)
        edges += n
    assert expected[1] == "none" and all(s.startswith("win") for s in expected[2:])
    cases += ["11 5 0 3 1 100 ??? ???", "11 5 0 3 100 1 ??? ???",
              "11 5 0 3 100 0 ??? ???", "11 5226 0000 1 100 8 ? ?"]
    expected += ["cut", "cut", "cut", "E duet 2 terminal"]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        serial = run(root, ["serial " + s for s in cases], 1)
        compare(serial, expected)
        for width in (1, 2):
            compare(run(root, ["duet " + s for s in cases], width), serial)
    print(len(cases), "paired plans match serial at both widths,", edges, "enumerated edges")


def shared_search(here, target, compiler, emit, engine, timeout, invoke):
    import subprocess
    import time

    cases = ["11 52 00 2 128 512 ?? ??", "11 52 00 1 128 512 ? ?",
             "11 5 0 3 128 512 ??? ???", "44 77 52 2 128 512 00 ??",
             "55 522 522 1 128 512 ? ?", "11 522 000 1 128 512 6 ?"]
    commands, expected = [], []
    for args in cases:
        result = exhaustive("plan " + args)[0]
        commands.append("race " + args)
        expected.append("none" if result.startswith("none ") else
                        f"cost {len(result.split()[1])} {result}")
    assert expected[1] == "none" and expected[-1].startswith("cost 1 win 6 0 ")
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        for width in (1, 2):
            compare(invoke(root, commands, width), expected)
        source = (here / "fixtures/score.vva").read_text()
        twin = root / "main.vva"
        twin.write_text(source)
        output = subprocess.check_output([compiler, "run", emit(root), "--engine", engine,
                                         "--grant", "threads=2", "--grant", "out"], timeout=timeout)
        assert output == b"42\n"
        twin.write_text(source.replace("score(right, 25)", "score(left, 25)"))
        proc = subprocess.run([compiler, "check", twin], capture_output=True, timeout=timeout)
        assert proc.returncode == 1 and (
            b":18:34: E_BORROW left.* conflicts with exclusive borrow held by $ (created at 18:17)"
            in proc.stderr), proc
        print("six paths and costs, widths 1,2, overlap refused at 18:34")
        if engine == "native":
            binary = root / "search"
            subprocess.run([compiler, "build", emit(here, "season.vva"), "-o", binary,
                            "--grant", "threads=2", "--grant", "input", "--grant", "out",
                            "--grant", f"levels={root}", "--grant", f"store={root}"],
                           check=True, timeout=timeout)
            batch = (commands[2] + "\n") * 60
            source = root / "input"
            source.write_text(batch)
            with source.open() as inp, (root / "output").open("w") as out:
                with subprocess.Popen([binary], stdin=inp, stdout=out) as child:
                    try:
                        tasks = Path(f"/proc/{child.pid}/task")
                        seen = []
                        deadline = time.monotonic() + min(30, timeout)
                        while child.poll() is None and time.monotonic() < deadline:
                            try:
                                tids = [t.name for t in tasks.iterdir()]
                            except FileNotFoundError:
                                break
                            if len(tids) > 1:
                                seen = tids
                                break
                            time.sleep(0.0005)
                        assert child.wait(timeout=timeout) == 0
                    finally:
                        if child.poll() is None:
                            child.kill()
            compare((root / "output").read_text().splitlines(), [expected[2]] * 60)
            print("native child", child.pid, "tasks", seen or "no overlap observed")
            assert len(seen) > 1
