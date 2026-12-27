from contextlib import closing, ExitStack
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from archive_check import pack_for
from audit_check import PIN, query_peer, typed
from duo_check import connect, scripted
from journal_check import session
from season_check import FIX, SOURCE, compare, decode, levels, trace


def rescue(here, root, compiler, emit, engine, timeout, board):
    with ExitStack() as stack:
        ir = scripted(here, root, emit,
                      "    if frames == 3 { deadline } else { deadline - 1 }")
        proc, peers, _, replies, send = connect(stack, compiler, ir, engine, root, timeout)
        send(0, "host 7")
        send(0, "order 1 0 1 5")
        peers[1].sendall(b"order 1 1 1 0\n")
        out, err = proc.communicate(timeout=timeout)
        assert proc.returncode == 0 and out == b"E peer 0 timeout\n", err
        compare(replies, [f"1 0 - - {board.record()} 1", "await 1"])
    ir = emit(here, "duo.vva")
    final, rows = trace(board, decode("5226", "0000"))
    expected = [f"1 1 - - {board.record()} 1", rows[1]]
    events = [(0, "resume 7"), (1, "order 1 1 1 0")]
    for tick, order in enumerate([2, 2, 6], 2):
        events.extend([(0, f"order 1 0 {tick} {order}"), (1, f"order 1 1 {tick} 0")])
        expected.extend(["await 1", rows[tick]])
    got = session(root, compiler, ir, engine, timeout, events)
    compare(got, expected + ["closed"])
    saved = (root / "turn").read_bytes()
    got = session(root, compiler, ir, engine, timeout,
                  [(0, "resume 7"), (1, "receipt 1 1 4 0"), (0, "submit 1")])
    compare(got, [f"1 0 5226 0000 {final.record()} 5", rows[4], "record 1 7 5226 0000", "closed"])
    assert (root / "turn").read_bytes() == saved
    return got[-2]


def league(here, target, compiler, run_compiler, emit, engine, timeout, run):
    with TemporaryDirectory(dir=target) as tmp, closing(sqlite3.connect(":memory:")) as db:
        root = Path(tmp)
        links = root / "peers"
        links.mkdir()
        pack = pack_for([6, 10, 35])
        (root / "pack").write_text(SOURCE)
        compare(run(root, ["bundle 6 10 35", "admit"]),
                ["bundle 3", "admit 3", "play 7 5226 0000", "play 11 54446 00000",
                 "play 36 544446 000000"])
        assert (root / "challenges").read_text() == pack
        (root / "pack").write_text(pack)
        (links / "pack").write_text(pack)
        catalog = levels(pack)
        commands = (FIX / "league.txt").read_text().splitlines()
        first = rescue(here, links, compiler, emit, engine, timeout, catalog[7][2])
        assert commands[1] == first
        commands[1] = first
        db.execute("CREATE TABLE attempts(id, mission, status, loads, turns, energy)")
        expected = ["open 7 11 36"]
        for line in commands[1:-2]:
            _, ident, mission, a, b = line.split()
            board, rows = trace(catalog[int(mission)][2], decode(a, b))
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?)", (int(ident), int(mission),
                       board.status, board.delivered, board.time, board.energy()))
            expected.extend([f"{line} {board.record()} {rows[-1]}", "open 7 11 36"])
        order = "loads DESC, turns, energy DESC"
        ranks = db.execute(f"SELECT RANK() OVER (ORDER BY {order}), * FROM attempts "
                           f"ORDER BY {order}, id").fetchall()
        assert [r[0] for r in ranks] == [1, 1, 3, 3, 5, 6]
        expected.append("league 6")
        expected.extend(f"rank {i} {j} {k} {s} Q {l} {t} {e}" for i,j,k,s,l,t,e in ranks)
        compare(run(root, commands), expected + ["export dataLeague 3 6"])
        queries = [("scan", "SELECT id, mission, status, loads, turns, energy FROM attempts "
                            f"ORDER BY {order}, id")]
        # The pinned peer accepts two grouping keys. Partition on the first
        # score field, then compare every group in the other two fields.
        for loads, in db.execute("SELECT DISTINCT loads FROM attempts ORDER BY loads DESC"):
            queries.append(("scan", "SELECT turns, energy, COUNT(id) AS n FROM attempts "
                            f"WHERE loads={loads} GROUP BY turns, energy ORDER BY turns, energy DESC"))
        result = query_peer(root, target, run_compiler, emit, engine, "dataLeague", queries)
        for _, query in queries:
            cursor = db.execute(query)
            header = result.pop(0).split("\t")
            assert header == ["C", *[d[0] for d in cursor.description]], (query, header)
            for row in cursor:
                assert result.pop(0).split("\t") == ["R", *map(typed, row)]
            assert result.pop(0).startswith("E\t")
        assert not result
        print("resumed league, replayed T, 6 ranks and 4 score groups via", PIN)
