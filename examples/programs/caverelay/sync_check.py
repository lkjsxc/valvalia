"""Inject errno 5 at the publication call, never at a peer or an oracle."""
from contextlib import ExitStack
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from duo_check import connect
from journal_check import session
from season_check import SOURCE, compare, levels, trace

REOPEN = (0, "resume 11")
FINISH = (1, "order 1 1 2 0")
RECEIPT = (1, "receipt 1 1 2 0")


def fixture(here, root, emit, mutant=False):
    for src in here.glob("*.vva"):
        shutil.copyfile(src, root / src.name)
    path = root / "storage.vva"
    body = path.read_text()
    for marker, call in [("file", "file.sync()"), ("directory", "root.sync()")]:
        start = body.index("pub fn replace_bytes")
        prefix, replace = body[:start], body[start:]
        assert replace.count(call) == 1
        failure = "Ok(())" if mutant and marker == "directory" else "Err(5i64)"
        site = f'if root.open_regular("{marker}").is_ok() {{ {failure} }} else {{ {call} }}'
        body = prefix + replace.replace(call, site)
    path.write_text(body)
    return emit(root, "duo.vva")


def states(a="52", b="00"):
    initial = levels()[11][2]
    before = trace(initial, [(5, 0)])[0]
    after, rows = trace(initial, [(5, 0), (int(a[1]), int(b[1]))])
    pending = f"1 1 5 0 {before.record()} 2"
    done = f"1 0 {a} {b} {after.record()} 3"
    header = f"turn1 11 {len(SOURCE)}\n{SOURCE}\npending "
    return pending, done, rows[2], header + "2 12 0 " + pending + "\n", header + "12 12 0 " + done + "\n"


def publish(root, compiler, ir, engine, timeout, pending):
    with ExitStack() as stack:
        proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
        send(*REOPEN)
        compare(replies, [pending])
        peers[1].sendall((FINISH[1] + "\nquit\n").encode())
        out, err = proc.communicate(timeout=timeout)
        assert proc.returncode == 0 and not err, (out, err)
        with peers[1].makefile("rb") as channel:
            return channel.read().decode().splitlines(), out.decode()


def sync_errors(here, target, compiler, emit, engine, timeout):
    pending, done, reply, old, new = states()
    clean = emit(here, "duo.vva")
    for mutant in (False, True):
        with TemporaryDirectory(dir=target) as tmp:
            root = Path(tmp)
            (root / "pack").write_text(SOURCE)
            turn = root / "turn"
            ir = fixture(here, root, emit, mutant)
            for fault, error in [("", ""), ("file", "sync"), ("directory", "uncertain")]:
                turn.write_text(old)
                if fault:
                    (root / fault).touch()
                got = publish(root, compiler, ir, engine, timeout, pending)
                want = ([], f"E disk 0 {error}\n") if fault else ([reply, "closed"], "")
                if got != want:
                    assert mutant and fault == "directory" and got == ([reply, "closed"], ""), got
                    print("premature receipt before reopen", reply)
                else:
                    assert not (mutant and fault == "directory"), "premature success survived"
                if fault:
                    (root / fault).unlink()
                assert turn.read_text() == (old if fault == "file" else new)
                stage = root / "pending"
                assert stage.exists() == (fault == "file")
                if stage.exists():
                    assert stage.read_text() == new
                retry = fault == "file"
                events = [REOPEN, FINISH if retry else RECEIPT, (0, "sync")]
                compare(session(root, compiler, clean, engine, timeout, events),
                        [pending if retry else done, reply, done, "closed"])
                assert turn.read_text() == new and not stage.exists()
    print("file and directory errors, restart, exactly one successful receipt, mutant detected")


def interrupted_delivery(here, target, compiler, emit, engine, timeout):
    pending, done, reply, old, new = states()
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        turn = root / "turn"
        for src in here.glob("*.vva"):
            shutil.copyfile(src, root / src.name)
        path = root / "duo.vva"
        body = path.read_text()
        marker = "                    send(&mut seat.peer, &answer)?;"
        assert body.count(marker) == 1
        # The unconditional return still rejects. Keep the borrowed row
        # through this exact frame decision, including the early return.
        stop = """                    if row.len() == 5 && row[0] == "order" && row[3] == "2" {
                        return Ok(None);
                    }
"""
        path.write_text(body.replace(marker, stop + marker))
        for cut in (True, False):
            turn.write_text(old)
            ir = emit(root if cut else here, "duo.vva")
            got = publish(root, compiler, ir, engine, timeout, pending)
            assert got == ([] if cut else [reply, "closed"], ""), got
            assert turn.read_text() == new
            compare(session(root, compiler, ir, engine, timeout, [REOPEN, RECEIPT]),
                    [done, reply, "closed"])
            assert turn.read_text() == new
    print("held row exit and delivered turn, identical image and recovered receipt")


def resolve(root, compiler, ir, engine, timeout, status, request, seat=1):
    with ExitStack() as stack:
        proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
        send(*REOPEN)
        compare(replies, [status])
        peers[seat].sendall((request + "\nquit\n").encode())
        out, err = proc.communicate(timeout=timeout)
        assert not proc.returncode and not err, (out, err)
        with peers[seat].makefile("rb") as channel:
            return channel.read().decode().splitlines(), out.decode()


def turn_errors(here, target, compiler, emit, engine, timeout):
    pending, done, _, old, new = states()
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        ir = fixture(here, root, emit)
        turn = root / "turn"
        for fault, suffix, reason in [
            ("", "52 0z", "4 decode order 0 1 2"),
            ("", "52 0", "4 decode sync 0 1 2"),
            ("", "54 00", "3 verify conflict 0 1 2"),
            ("file", "52 00", "0 save sync 0 1 2"),
            ("directory", "52 00", "0 save uncertain 1 1 2"),
            ("", "52 00", ""),
        ]:
            turn.write_text(old)
            if fault:
                (root / fault).touch()
            got = resolve(root, compiler, ir, engine, timeout, pending, "resolve 1 2 " + suffix)
            want = ([], "E resolve " + reason + "\n") if reason else (["resolved " + done, "closed"], "")
            assert got == want, (got, want)
            if fault:
                (root / fault).unlink()
            assert turn.read_text() == (new if not reason or fault == "directory" else old)
        print("decode, verify and save errors preserve attempt, tick and uncertainty")


def sealed_scores(here, target, compiler, emit, engine, timeout):
    import subprocess

    pending, done, _, old, new = states()
    score = trace(levels()[11][2], [(5, 0), (2, 0)])[1][-1]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        turn = root / "turn"
        ir = emit(here, "duo.vva")
        turn.write_text(old)
        check = (0, "confirm")
        compare(session(root, compiler, ir, engine, timeout,
                        [REOPEN, check, (1, "resolve 1 2 52 00"), check]),
                [pending, "E confirm 0 pending", "resolved " + done, score, "closed"])
        assert turn.read_text() == new
        compare(session(root, compiler, ir, engine, timeout, [REOPEN, check]),
                [done, score, "closed"])
        turn.write_text(new.replace("S 2 ", "S 3 "))
        session(root, compiler, ir, engine, timeout, [], "E turn 0 mismatch\n")
        for src in here.glob("*.vva"):
            shutil.copyfile(src, root / src.name)
        duo = root / "duo.vva"
        marker = "confirmed::Confirmed::open(root, pack, id).map(|turn| turn.record())"
        assert duo.read_text().count(marker) == 1
        duo.write_text(duo.read_text().replace(marker, "Ok(scoring::forge(game).record())"))
        with (root / "scoring.vva").open("a") as source:
            source.write("""
pub fn forge(game: &crate::round::Round) -> crate::confirmed::Confirmed {
    crate::confirmed::Confirmed { score: measure(&game.log.state), victory: true,
        mission: 11, orders: crate::tracks::encode(&game.log.pairs) }
}
""")
        proc = subprocess.run([compiler, "check", duo], text=True, capture_output=True, timeout=timeout)
        site = ("scoring.vva:82:5: E_SEAL only the defining unit may access a sealed representation "
                "through a declared member of confirmed::Confirmed in scoring::forge")
        assert proc.returncode == 1 and site in proc.stderr, proc
        print("pending and changed replay refused, verified", score, site)


def rejoin(here, target, compiler, emit, engine, timeout):
    pending, done, reply, old, new = states()
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        turn = root / "turn"
        turn.write_text(old)
        request = "resolve 1 2 52 00"
        fault = fixture(here, root, emit)
        (root / "file").touch()
        got = resolve(root, compiler, fault, engine, timeout, pending, request)
        assert got == ([], "E resolve 0 save sync 0 1 2\n") and turn.read_text() == old
        (root / "file").unlink()
        # Interrupt the retry after sync, before sending the peer's answer.
        for src in here.glob("*.vva"):
            shutil.copyfile(src, root / src.name)
        path = root / "duo.vva"
        marker = "                    send(&mut seat.peer, &answer)?;"
        stop = '                    if row[0] == "resolve" { return Ok(None); }\n'
        assert path.read_text().count(marker) == 1
        path.write_text(path.read_text().replace(marker, stop + marker))
        lost = emit(root, "duo.vva")
        assert resolve(root, compiler, lost, engine, timeout, pending, request) == ([], "")
        assert turn.read_text() == new
        identity = turn.stat().st_ino
        clean = emit(here, "duo.vva")
        for suffix in ["52 00", "52 04", "02 00", "54 00", "52 00"]:
            got = resolve(root, compiler, clean, engine, timeout, done, "resolve 1 2 " + suffix)
            want = (["resolved " + done, "closed"], "") if suffix == "52 00" else (
                [], "E resolve 3 verify conflict 0 1 2\n")
            assert got == want, (got, want)
            assert turn.read_text() == new and turn.stat().st_ino == identity
        compare(session(root, compiler, clean, engine, timeout, [REOPEN, RECEIPT, (0, "confirm")]),
                [done, reply, "Q 0 2 5", "closed"])
        print("lost retry reply, equal twice and three divergent tracks, one energy debit")


def award(here, target, compiler, emit, engine, timeout):
    from season_check import decode

    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        turn = root / "turn"
        clean = emit(here, "duo.vva")
        pending, done, _, old, new = states()
        command = (0, "award 2")
        for image, status, reason in [(old, pending, "E confirm 0 pending"),
                                      (new, done, "E award 0 unfinished")]:
            turn.write_text(image)
            compare(session(root, compiler, clean, engine, timeout, [REOPEN, command]),
                    [status, reason, "closed"])
        initial = levels()[11][2]
        before = trace(initial, decode("522", "000"))[0]
        after, rows = trace(initial, decode("5226", "0000"))
        pending = f"1 1 522 000 {before.record()} 4"
        done = f"1 0 5226 0000 {after.record()} 5"
        head = f"turn1 11 {len(SOURCE)}\n{SOURCE}\npending "
        turn.write_text(head + "6 12 0 " + pending + "\n")
        fault = fixture(here, root, emit)
        (root / "directory").touch()
        got = resolve(root, compiler, fault, engine, timeout, pending, "resolve 1 4 5226 0000")
        assert got == ([], "E resolve 0 save uncertain 1 1 4\n"), got
        visible = head + "12 12 0 " + done + "\n"
        assert turn.read_text() == visible
        journal = root / "journal.vva"
        marker = 'storage::io(store.sync(), "uncertain")?;'
        assert journal.read_text().count(marker) == 1
        repeated = 'if store.open_regular("directory").is_ok() { Err(5i64) } else { store.sync() }'
        journal.write_text(journal.read_text().replace(marker, marker.replace("store.sync()", repeated)))
        refused = emit(root, "duo.vva")
        with ExitStack() as stack:
            proc, peers, _, _, _ = connect(stack, compiler, refused, engine, root, timeout)
            peers[0].sendall(b"resume 11\naward 2\n")
            out, err = proc.communicate(timeout=timeout)
            assert not proc.returncode and out == b"E disk 0 uncertain\n" and not err, (out, err)
            assert peers[0].recv(1) == b"" and turn.read_text() == visible
        compare(session(root, compiler, clean, engine, timeout, [REOPEN, command]),
                [done, "record 2 11 5226 0000 " + rows[-1], "closed"])
        assert turn.read_text() == visible
        print("repeated directory failure withheld status and award, sealed win after clean reopen")
