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
