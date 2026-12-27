from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from audit_check import PEER
from history_check import RUNS, saved
from season_check import SOURCE, compare

REV = "394a50339cc6136dc472e6f3316dfa807c227b21"


def ranked_pages(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp, closing(sqlite3.connect(":memory:")) as db:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        content, _, boards = saved(RUNS)
        (root / "campaign").write_text(content)
        db.execute("create table attempts(id, mission, status, loads, turns, energy)")
        db.executemany("insert into attempts values(?,?,?,?,?,?)",
                       [(i, run[0], b.status, b.delivered, b.time, b.energy())
                        for i, (run, b) in enumerate(zip(RUNS, boards), 1)])
        sql = "select rank() over(order by loads desc, turns, energy desc) as r, * from attempts"
        order = " order by r, id"
        all_rows = db.execute(sql + order).fetchall()
        wins = db.execute(sql + " where status=1" + order).fetchall()
        assert len({row[0] for row in wins}) < len(wins) < len(all_rows)
        expected = []
        for i in range(len(boards)+1):
            expected.append("league 9")
            for rank, j, key, status, loads, turns, energy in all_rows[i:i+1]:
                expected.append(f"rank {rank} {j} {key} {status} Q {loads} {turns} {energy}")
        commands = [f"league {i} 1" for i in range(len(boards)+1)]
        compare(invoke(root, commands + ["export dataRank"]), expected + ["export dataRank 7 9"])
        archive = root / "query.tar"
        subprocess.run(["git", "archive", "-o", archive, REV, PEER, "LICENSE", "NOTICE"],
                       check=True, timeout=30)
        subprocess.run(["tar", "-xf", archive, "-C", root], check=True, timeout=30)
        peer = root / PEER
        library = peer / "ranked.vva"
        assert not library.exists()
        shutil.copyfile(here / library.name, library)
        assert library.read_bytes() == (here / library.name).read_bytes()
        modules = (peer / "main.vva").read_text().split("pub fn main(")[0]
        (peer / "query_rank.vva").write_text(modules + (here / "fixtures/query_rank.vva").read_text())
        proc = subprocess.run([compiler, "run", emit(peer, "query_rank.vva"), "--engine", engine,
                               "--grant", f"tables={root / 'dataRank'}", "--grant", "out"],
                              check=True, text=True, stdout=subprocess.PIPE, timeout=timeout)
        compare(proc.stdout.splitlines(), [f"{rank} {i}" for rank, i, *_ in wins])
        print("ranked one-row pages", len(boards), "attempts", len(wins), "query wins", REV)
