"""Fresh processes and peer barriers. Every expected state comes from Board."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import shutil

from duo_check import connect, START
from oracle import Board
from season_check import compare, trace


def session(root, compiler, ir, engine, timeout, messages, fatal=None):
    with ExitStack() as stack:
        proc, peers, accept, replies, send = connect(stack, compiler, ir, engine, root, timeout)
        for seat, line in messages:
            send(seat, line)
        if fatal:
            peers[0].sendall(b"resume 11\n")
        else:
            send(0, "quit")
        out, err = proc.communicate(timeout=timeout)
        assert not proc.returncode and out.decode() == (fatal or ""), (out, err)
        return replies


def forget(here, root):
    for file in here.glob("*.vva"):
        shutil.copyfile(file, root / file.name)
    path = root / "journal.vva"
    text = path.read_text()
    marker = "    Ok(game)\n"
    assert text.count(marker) == 1
    path.write_text(text.replace(marker, "    game.slots[0] = None;\n" + marker))


def journal(here, target, compiler, emit, engine, timeout):
    a, b = (0, "order 1 0 1 5"), (1, "order 1 1 1 0")
    start = (0, "host 11")
    reopen = (0, "resume 11")
    initial = Board(START)
    final, rows = trace(initial, [(5, 0)])
    empty = f"1 0 - - {initial.record()} 1"
    pending = f"1 1 - - {initial.record()} 1"
    done = f"1 0 5 0 {final.record()} 2"
    for mutant in (False, True):
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            root = Path(tmp)
            pack = root / "pack"
            pack.write_text(f"relay1\n11 Drift 0 1 - {START}\n")
            if mutant:
                forget(here, root)
            ir = emit(root if mutant else here, "duo.vva")

            def talk(*messages, fatal=None):
                return session(root, compiler, ir, engine, timeout, messages, fatal)

            compare(talk(start), [empty, "closed"])
            image = root / "turn"
            blank = image.read_bytes()
            compare(talk(reopen, a, b), [empty, "await 1", rows[1], "closed"])
            image.write_bytes(blank)
            compare(talk(reopen, a), [empty, "await 1", "closed"])
            half = image.read_bytes()
            got = talk(reopen, b, (0, "sync"))
            try:
                compare(got, [pending, rows[1], done, "closed"])
            except AssertionError:
                assert mutant
                compare(got, [empty, "await 0", f"1 2 - - {initial.record()} 1", "closed"])
                print("restored B alone", got[1], "instead of", rows[1], "empty restart agrees")
                continue
            assert not mutant, "lost-order mutant survived"
            committed = image.read_bytes()
            image.write_bytes(half)
            # End the socket server between the publication and its reply.
            crash = root / "crash"
            crash.mkdir()
            for file in here.glob("*.vva"):
                shutil.copyfile(file, crash / file.name)
            path = crash / "duo.vva"
            marker = "                    send(&mut seat.peer, &answer)?;"
            assert path.read_text().count(marker) == 1
            stop = "                    if old != game.log.state.tick { return Ok(None); }\n"
            path.write_text(path.read_text().replace(marker, stop + marker))
            with ExitStack() as stack:
                proc, peers, _, replies, send = connect(stack, compiler, emit(crash, "duo.vva"),
                                                       engine, root, timeout)
                send(*reopen)
                compare(replies, [pending])
                peers[1].sendall((b[1] + "\n").encode())
                out, err = proc.communicate(timeout=timeout)
                assert not out and not proc.returncode and peers[1].recv(1) == b"", err
            assert image.read_bytes() == committed
            compare(talk(reopen, (1, "receipt 1 1 1 0"), b, (0, "sync")),
                    [done, rows[1], "E order 1 stale", done, "closed"])
            assert image.read_bytes() == committed
            compare(talk(reopen, (0, "rewind 1 0"), (1, "order 2 1 1 4")),
                    [done, "rewound 2 0 - - " + initial.record() + " 1", "await 0", "closed"])
            compare(talk(reopen, (0, "order 2 0 1 5")),
                    [f"2 2 - - {initial.record()} 1", trace(initial, [(5, 4)])[1][1], "closed"])
            image.write_bytes(half[:-2])
            compare(talk(fatal="E turn 0 mismatch\n"), [])
            image.write_bytes(half)
            pack.write_text(pack.read_text().replace("Drift", "Shift"))
            compare(talk(fatal="E turn 0 pack\n"), [])
            print("journal restart empty, A, B, before reply, retry, rewind, truncated and foreign")
