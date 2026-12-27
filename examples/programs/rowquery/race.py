"""Scripted overlap. Start each compiler separately and park its fixture."""
import os
import selectors
import shutil
import signal
import subprocess


def launch(processes, program, engine, *flags):
    p = subprocess.Popen([os.environ["VALVALIA_COMPILER"], "run", program, "--engine", engine,
                          "--grant", "input", "--grant", "out", *flags],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         start_new_session=True)
    processes.append(p)
    return p


def ready(p, expected):
    with selectors.DefaultSelector() as poll:
        poll.register(p.stdout, selectors.EVENT_READ)
        assert poll.select(180), "process barrier timeout"
        line = p.stdout.readline()
        assert line == expected, (line, p.args)


def compete(here, s, engine, command, emit):
    root = s.root / "race"
    catalog = root / "catalog"
    catalog.mkdir(parents=True)
    for name, start in [("old", 1), ("red", 11), ("blue", 21)]:
        s.dataset("race" + name, **{table: ("n:i64", [(start+i,)]) for i, table in enumerate("ABC")})
        shutil.copytree(s.root / ("race" + name), catalog / name)
    shutil.copytree(catalog / "red", catalog / "partial")
    (catalog / "partial/C.csv").unlink()
    current = catalog / "CURRENT"
    current.write_text("old\n")
    program = emit(here / "publish.vva", root / "publish.vvair")
    flags = ["--grant", f"read={catalog}", "--grant", f"catalog={catalog}", "--grant", "options", "--", "old"]
    assert command("run", program, "--engine", engine, "--grant", "input", "--grant", "out", *flags,
                   "partial", stdin="+") == "!\topen\t2\n"
    assert current.read_text() == "old\n"
    processes = []
    try:
        reader = launch(processes, here / "hold.vva", engine, "--grant", f"tables={root}")
        ready(reader, b"catalog/old\n")
        writers = {}
        for name in ["red", "blue"]:
            p = launch(processes, program, engine, *flags, name)
            ready(p, b"ready\n")
            writers[name] = p
        assert current.read_text() == "old\n"
        for p in writers.values():
            p.stdin.write(b"+")
            p.stdin.flush()
        replies = {}
        for name, p in writers.items():
            replies[name], err = p.communicate(timeout=60)
            assert p.returncode == 0, err
        selected = current.read_text()
        assert sorted(replies.values()) == [b"!\tstale\t0\n", b"published\n"] and replies[selected] == b"published\n"
        raw, err = reader.communicate(b"+", timeout=60)
        assert reader.returncode == 0, err
        base = 11 if selected == "red" else 21
        assert raw == (f"1 {base}\n2 {base+1}\n3 {base+2}\ncatalog/{selected}\n").encode(), raw
        assert not (catalog / "CURRENT.new").exists()
    finally:
        for p in processes:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate()
    print("complete 3/3 writer outcomes, held and reopened snapshots coherent", selected)
