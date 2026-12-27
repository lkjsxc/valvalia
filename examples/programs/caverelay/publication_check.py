"""Stop only a private child blocked on a socket barrier in a scratch build."""
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import signal
import socket
import subprocess
from tempfile import TemporaryDirectory

from history_check import RUNS, saved
from season_check import SOURCE, compare


@contextmanager
def interrupted(root, args, data, timeout):
    path = root / "barrier"
    path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.settimeout(timeout)
        listener.bind(str(path.resolve()))
        listener.listen(1)
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True) as child:
            try:
                child.stdin.write(data.encode())
                child.stdin.close()
                peer, _ = listener.accept()
                with peer:
                    peer.settimeout(timeout)
                    assert peer.recv(1) == b"!"
                    try:
                        yield
                    finally:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait(timeout=timeout)
                        assert child.returncode == -signal.SIGKILL
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=timeout)


def pause(directory):
    return f"""
        let mut marker = {directory}.unix_connect("barrier").unwrap();
        marker.set_nonblocking(false).unwrap();
        marker.write_all(b"!").unwrap();
        let mut hold = [0u8; 1];
        marker.read(&mut hold).unwrap();
"""


def season_args(root, compiler, ir, engine):
    return [compiler, "run", ir, "--engine", engine, "--grant", f"levels={root}",
            "--grant", f"store={root}", "--grant", "input", "--grant", "out",
            "--grant", "threads=1"]


def writers(here, target, compiler, emit, engine, timeout, run):
    foreign_parent(here, target, compiler, emit, engine, timeout)
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        compare(run(root, ["begin", "generation"]), ["open 11", "generation 0"])
        for source in here.glob("*.vva"):
            shutil.copyfile(source, root / source.name)
        path = root / "season.vva"
        marker = '    storage::io(lock.lock_exclusive(), "busy")?;'
        assert path.read_text().count(marker) == 1
        path.write_text(path.read_text().replace(marker, marker + pause("store")))
        args = season_args(root, compiler, emit(root, "season.vva"), engine)
        first, other = "record 1 11 5226 0000", "record 1 11 5226 1000"
        with interrupted(root, args, first + "\n", timeout):
            compare(run(root, [other]), ["E disk 0 busy"])
            assert (root / "campaign").read_text() == saved([])[0]
        compare(run(root, [first]), saved(RUNS[:1])[0].splitlines()[-2:])
        compare(run(root, [other, "generation"]), ["E record 1 sequence", "generation 1"])
        both, restored, _ = saved(RUNS[:2])
        compare(run(root, ["record 2 11 5226 1000"]), both.splitlines()[-2:])
        compare(run(root, ["generation", "audit"]), ["generation 2", *restored])
        assert (root / "campaign").read_text() == both
        print("campaign writer contention, owner killed, stale write, retry, 2 reopened scores")


def probes(here, root):
    for source in here.glob("*.vva"):
        shutil.copyfile(source, root / source.name)
    path = root / "storage.vva"
    original = path.read_text()
    start = original.index("    discard(root)?;")
    lines = original[start:].splitlines()
    assert [line.strip().split("(")[0] for line in lines] == [
        "discard", "let mut file = io", "io", "io", "drop", "io", "io", "}"]
    # Preserve all effects, including the final sync, with a socket stop
    # between each pair. The parent selects exactly one stop by filename.
    lines[-2] += "?;"
    lines[-1] = "    Ok(())\n}"
    script = original[:start]
    for index, line in enumerate(lines):
        script += f'    if root.open_regular("cut{index}").is_ok() {{\n'
        script += pause("root") + "    }\n" + line + "\n"
    path.write_text(script)


def published(cut, loss):
    # A sync of the new inode does not commit its directory name.
    # Loss discards all directory changes since the last directory sync.
    inode, visible, durable = False, False, False
    for step in ("discard", "open", "write", "sync", "close", "rename", "directory")[:cut]:
        if step == "sync":
            inode = True
        if step == "rename":
            visible = inode
        if step == "directory":
            durable = visible
    return durable if loss else visible


def kill_turn(root, compiler, ir, engine, timeout, initial):
    from contextlib import ExitStack
    from duo_check import connect
    with ExitStack() as stack:
        path = root / "barrier"
        path.unlink(missing_ok=True)
        listener = stack.enter_context(socket.socket(socket.AF_UNIX))
        listener.settimeout(timeout)
        listener.bind(str(path.resolve()))
        listener.listen(1)
        proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
        send(0, "resume 11")
        compare(replies, [initial])
        peers[1].sendall(b"order 1 1 2 0\n")
        peer = stack.enter_context(listener.accept()[0])
        peer.settimeout(timeout)
        assert peer.recv(1) == b"!"
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=timeout)
        assert proc.returncode == -signal.SIGKILL
        assert peers[1].recv(1) == b""


def recovery(here, target, compiler, emit, engine, timeout, run):
    from journal_check import session
    from season_check import levels, trace
    first = [(11, "5", "0")]
    both = first + [(11, "52", "00")]
    history = [saved(first), saved(both)]
    board = levels()[11][2]
    before = trace(board, [(5, 0)])[0]
    after, records = trace(board, [(5, 0), (2, 0)])
    states = [f"1 1 5 0 {before.record()} 2", f"1 0 52 00 {after.record()} 3"]
    turns = [(f"turn1 11 {len(SOURCE)}\n{SOURCE}\npending {slot} 12 0 {state}\n").encode()
             for slot, state in zip([2, 12], states)]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        probes(here, root)
        season = season_args(root, compiler, emit(root, "season.vva"), engine)
        duo = emit(root, "duo.vva")
        clean = emit(here, "duo.vva")
        (root / "pack").write_text(SOURCE)
        campaign, turn, pending = root / "campaign", root / "turn", root / "pending"
        for cut in range(8):
            marker = root / f"cut{cut}"
            marker.touch()
            campaign.write_text(history[0][0])
            with interrupted(root, season, "record 2 11 52 00\n", timeout):
                pass
            for loss in [False, True]:
                index = int(published(cut, loss))
                if loss:
                    campaign.write_text(history[index][0])
                    pending.unlink(missing_ok=True)
                assert campaign.read_text() == history[index][0]
                compare(run(root, ["recover", "audit"]),
                        [f"generation {1+index}", *history[index][1]])
                assert not pending.exists()
            turn.write_bytes(turns[0])
            kill_turn(root, compiler, duo, engine, timeout, states[0])
            for loss in [False, True]:
                index = int(published(cut, loss))
                if loss:
                    turn.write_bytes(turns[index])
                    pending.unlink(missing_ok=True)
                assert turn.read_bytes() == turns[index]
                check = [(0, "resume 11"), (1, ("receipt" if index else "order") + " 1 1 2 0"),
                         (0, "rewind 1 1")]
                replies = session(root, compiler, clean, engine, timeout, check)
                compare(replies, [states[index], records[2], f"rewound 2 0 5 0 {before.record()} 2",
                                  "closed"])
                assert not pending.exists()
            marker.unlink()
    print("16 publication stops, 16 process restarts and 16 modeled loss recoveries")


def foreign_parent(here, target, compiler, emit, engine, timeout):
    # Parent keys are meaningful only in the issuing mission. Give each
    # graph a child and ask for the path ending at the child's parent.
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        for module in ["model.vva", "route.vva"]:
            shutil.copyfile(here / module, root / module)
        text = (here / "fixtures" / "brand.vva").read_text()
        text = text[:text.index("    let path =")] + r'''    let peer = right.insert(Node { via: Some((other, Orders { a: 0, b: 2 })) });
    let path = reconstruct(&left, root);
    assert!(path.is_empty());
    out.write(b"root\n");
}
'''
        entry = root / "main.vva"
        entry.write_text(text)
        proc = subprocess.run([compiler, "run", emit(root), "--engine", engine, "--grant", "out"],
                              capture_output=True, timeout=timeout)
        assert not proc.returncode and proc.stdout == b"root\n", proc
        entry.write_text(text.replace("reconstruct(&left, root)", "reconstruct(&left, other)"))
        proc = subprocess.run([compiler, "check", entry], capture_output=True, timeout=timeout)
        assert proc.returncode == 1 and b":18:16: E_BRAND foreign arena handle" in proc.stderr, proc
        print("parent twin root and foreign E_BRAND at 18:16")
