"""Two private stream peers. Advance by replies, with no timing guesses."""
from contextlib import ExitStack
from pathlib import Path
import os
import shutil
import signal
import socket
import subprocess
import tempfile

from oracle import Board
from season_check import compare, trace

START = "M 4 1 5 0 4 3 4 0002 1000"


def connect(stack, compiler, ir, engine, root, timeout):
    listeners, args = [], [compiler, "run", ir, "--engine", engine]
    for grant in ["clock", "ready", "out", f"links={root}", f"levels={root}"]:
        args.extend(["--grant", grant])
    for name in ("a", "b"):
        path = str(root.resolve() / name)
        listener = stack.enter_context(socket.socket(socket.AF_UNIX))
        listener.settimeout(timeout)
        Path(path).unlink(missing_ok=True)
        listener.bind(path)
        listener.listen(2)
        listeners.append(listener)
        args.extend(["--grant", f"{name}=unix:{path}"])
    proc = stack.enter_context(subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                               start_new_session=True))
    def cleanup():
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    stack.callback(cleanup)

    def accept(seat):
        peer = stack.enter_context(listeners[seat].accept()[0])
        peer.settimeout(15)
        return peer

    peers = [accept(0), accept(1)]
    replies = []

    def transact(seat, message):
        sock = peers[seat]
        if message:
            sock.sendall((message + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = sock.recv(512)
            assert chunk and len(data) < 1024, data
            data += chunk
        replies.append(data.decode().strip())

    return proc, peers, accept, replies, transact


def converse(stack, compiler, ir, engine, root, timeout, season=False):
    proc, peers, accept, replies, transact = connect(stack, compiler, ir, engine, root, timeout)
    transact(0, "join 11")
    if season:
        for tick, action in enumerate([5, 2, 2, 6], 1):
            first = tick % 2
            for seat in [first, 1 - first]:
                transact(seat, f"order 1 {seat} {tick} {action if seat == 0 else 0}")
                if seat == first and tick == 1:
                    transact(seat, "submit 1")
        transact(0, "submit 1")
    else:
        transact(1, "order 1 1 1 0")
        transact(1, "order 1 1 1 0")
        transact(1, "order 1 1 1 4")
        peers[1].sendall(b"ord")
        peers[1].close()
        peers[1] = accept(1)
        transact(1, "")
        transact(1, "sync")
        transact(0, "order 1 1 1 2")
        transact(0, "order 1 0 1 2")
        transact(0, "order 1 0 1 2")
        transact(0, "rewind 1 0")
        transact(0, "order 1 0 1 2")
        transact(1, "order 2 1 1 0")
        transact(0, "order 2 0 1 0")
        transact(0, "rewind 2 0")
        transact(0, "order 3 0 1 2")
        transact(1, "order 3 1 1 0")
    transact(1, "quit")
    out, err = proc.communicate(timeout=timeout)
    assert not proc.returncode and not out, (out, err, proc.returncode)
    return replies


def verify_duo(replies):
    board = Board(START)
    east = trace(board, [(2, 0)])[1][1]
    wait = trace(board, [(0, 0)])[1][1]
    state = board.record()
    expected = [f"1 0 - - {state} 1", "await 0", "duplicate", "E order 4 conflict",
                "connected", f"1 2 - - {state} 1", "E order 2 seat", east, "E order 1 stale",
                f"rewound 2 0 - - {state} 1", "E order 1 stale", "await 0", wait,
                f"rewound 3 0 - - {state} 1", "await 1", east, "closed"]
    compare(replies, expected)


def partners(here, target, compiler, emit, engine, timeout):
    for mutant in (False, True):
        with tempfile.TemporaryDirectory(dir=target) as temp, ExitStack() as stack:
            root = Path(temp)
            (root / "pack").write_text(f"relay1\n11 Drift 0 1 - {START}\n")
            source = here
            if mutant:
                source = root
                for file in here.glob("*.vva"):
                    shutil.copyfile(file, root / file.name)
                path = root / "round.vva"
                text = path.read_text()
                marker = "attempt != round.attempt || tick !="
                assert text.count(marker) == 1
                path.write_text(text.replace(marker, "tick !="))
            replies = converse(stack, compiler, emit(source, "duo.vva"), engine, root, timeout)
            try:
                verify_duo(replies)
            except AssertionError as failure:
                assert mutant and failure.args == ((10, "await 1", "E order 1 stale"),), failure
                east = trace(Board(START), [(2, 0)])[1][1]
                assert replies[11:13] == [east, "E order 1 stale"]
                assert replies[:10] == correct[:10] and replies[13:] == correct[13:]
                print("17 peer replies, stale mutant", replies[10:13], "fresh control", replies[15])
            else:
                assert not mutant, "attempt-blind mutant survived"
                correct = replies

def full_season(here, target, compiler, emit, engine, timeout, run):
    from history_check import saved
    from season_check import FIX, SOURCE, DEMO, levels, decode
    with tempfile.TemporaryDirectory(dir=target) as temp, ExitStack() as stack:
        root = Path(temp)
        (root / "pack").write_text(SOURCE)
        replies = converse(stack, compiler, emit(here, "duo.vva"), engine, root, timeout, True)
        first = levels()[11][2]
        rows = trace(first, decode("5226", "0000"))[1]
        expected = [f"1 0 - - {first.record()} 1"]
        for tick in range(1, 5):
            expected.append(f"await {1 - tick % 2}")
            if tick == 1:
                expected.append("E submit 1 incomplete")
            expected.append(rows[tick])
        compare(replies, expected + ["record 1 11 5226 0000", "closed"])
        commands = (FIX / "full.txt").read_text().splitlines()
        assert commands[1] == replies[-2]
        commands[1] = replies[-2]
        records, want = [], ["open 11"]
        for line in DEMO:
            _, key, x, y = line.split()
            records.append((int(key), x, y))
            content, restored, boards = saved(records)
            want += content.splitlines()[-2:]
        assert len(boards) == 7 and all(board.status == 1 for board in boards)
        compare(run(root, commands), want + restored)
        assert (root / "campaign").read_text() == content
        print("peer submission and complete season", len(replies), "replies", len(want + restored), "records")


def scripted(here, root, emit, body):
    for file in here.glob("*.vva"):
        shutil.copyfile(file, root / file.name)
    path = root / "duo.vva"
    text = path.read_text()
    marker = "    clock.nanoseconds().unwrap()\n}"
    assert text.count(marker) == 1
    path.write_text(text.replace(marker, body + "\n}"))
    return emit(root, "duo.vva")


def races(here, target, compiler, emit, engine, timeout):
    # Drive the clock sample only. Readiness, framing and reconnect are real.
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(f"relay1\n11 Drift 0 1 - {START}\n")
        initial = Board(START)
        state = initial.record()
        for extra in range(3):
            ir = scripted(here, root, emit, f"""
    if frames == 4 {{ deadline - 1 + {extra} }} else if frames == 5 {{ deadline }}
    else {{ deadline - 100 }}
""")
            with ExitStack() as stack:
                proc, peers, accept, replies, send = connect(stack, compiler, ir, engine, root, timeout)
                send(0, "join 11")
                send(0, "rewind 1 0")
                send(0, "order 2 0 1 2")
                peers[1].sendall(b"order 2 1 1 ")
                peers[1].close()
                peers[1] = accept(1)
                send(1, "")
                expected = [f"1 0 - - {state} 1", f"rewound 2 0 - - {state} 1",
                            "await 1", "connected"]
                if extra:
                    peers[1].sendall(b"order 2 1 1 0\n")
                    assert peers[1].recv(512) == b""
                else:
                    send(1, "order 2 1 1 0")
                    expected.append(trace(initial, [(2, 0)])[1][1])
                    # Frame 5 at the new deadline expires too.
                    peers[0].sendall(b"sync\n")
                out, err = proc.communicate(timeout=timeout)
                assert not proc.returncode and out == b"E peer 0 timeout\n", (out, err)
                compare(replies, expected)
        print("3 socket races after rewind and disconnect, -1 ns committed, 0/+1 cancelled")
