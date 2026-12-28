"""Use the real Row Query program and compare ordered typed rows with SQLite."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from history_check import RUNS, saved
from season_check import levels, compare, trace, decode

PIN = "f0d4145a9baacc1a90f8d456ef95d53c929040bb"
PEER = "examples/programs/rowquery"
QUERIES = [
    ("split-hash", "SELECT m.id AS mid, m.name AS title, COUNT(a.id) AS plays "
                   "FROM missions m LEFT JOIN attempts a ON m.id=a.mission "
                   "GROUP BY m.id, m.name ORDER BY mid"),
    ("nested", "SELECT m.id AS mid FROM missions m LEFT JOIN attempts a ON m.id=a.mission "
               "WHERE a.id IS NULL ORDER BY mid"),
    ("scan", "SELECT id AS aid, turns AS ticks, energy AS charge FROM attempts "
             "WHERE mission=11 AND status=1 ORDER BY ticks, charge DESC, aid"),
]


def dataset(db, folder):
    assert (folder / "schema").read_text() == (
        "missions id:i64 name:text needs:i64 loads:i64 budget:i64\n"
        "attempts id:i64 mission:i64 status:i64 loads:i64 turns:i64 energy:i64\n")
    db.execute("CREATE TABLE missions(id, name, needs, loads, budget)")
    db.execute("CREATE TABLE attempts(id, mission, status, loads, turns, energy)")
    missions = [(key, name, needs, board.total, board.limit)
                for key, (name, needs, board) in levels().items()]
    attempts = [(i, RUNS[i-1][0], b.status, b.delivered, b.time, b.energy())
                for i, b in enumerate(saved(RUNS)[2], 1)]
    for table, rows in [("missions", missions), ("attempts", attempts)]:
        slots = ",".join("?" for _ in rows[0])
        db.executemany(f"INSERT INTO {table} VALUES({slots})", rows)
        csv = "".join(",".join(map(str, row)) + "\n" for row in rows)
        assert (folder / (table + ".csv")).read_text() == csv


def typed(value):
    return ("i" if type(value) is int else "t") + str(value)


def audit(run, root, target, compiler, emit, engine):
    compare(run(root, ["export data1", "export data1", "export ../bad"]),
            ["export data1 7 9", "E disk 0 dataset", "E export 1 name"])
    result = query_peer(root, target, compiler, emit, engine, "data1", QUERIES)
    with closing(sqlite3.connect(":memory:")) as db:
        dataset(db, root / "data1")
        count = 0
        for mode, query in QUERIES:
            cursor = db.execute(query)
            columns = ["C", *[d[0] for d in cursor.description]]
            assert result.pop(0).split("\t") == columns, columns
            rows = cursor.fetchall()
            got = [result.pop(0).split("\t") for row in rows]
            assert got == [["R", *map(typed, row)] for row in rows], (got, rows)
            assert result.pop(0).startswith("E\t")
            count += len(rows)
        assert not result and rows == [(1, 4, 4), (2, 4, 4)]
    winner = int(got[0][1][1:])
    key, a, b = RUNS[winner - 1]
    final, rows = trace(levels()[key][2], decode(a, b))
    assert final.status == 1
    compare(run(root, [f"show {winner}"]), [f"attempt {winner} {key}", *rows])
    print("Row Query", PIN, count, "ordered rows, winner", winner, rows[-1])


def query_peer(root, target, compiler, emit, engine, name, queries):
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        archive = Path(tmp) / "peer.tar"
        subprocess.run(["git", "archive", "-o", archive, PIN, PEER, "LICENSE", "NOTICE"],
                       check=True, timeout=30)
        subprocess.run(["tar", "-xf", archive, "-C", tmp], check=True, timeout=30)
        ir = emit(Path(tmp) / PEER)
        data = "".join(f"{name}\t{mode}\t{query}\n" for mode, query in queries)
        result = compiler("run", ir, "--engine", engine, "--grant", f"tables={root}",
                          "--grant", "input", "--grant", "out", "--grant", "threads=2",
                          data=data).splitlines()
    return result
