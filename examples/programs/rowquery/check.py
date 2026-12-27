"""Independent typed fixture generator, SQLite oracle and local rejection tests."""
import argparse
from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

HERE = Path(__file__).parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def command(*args, stdin="", reject=False):
    result = subprocess.run([COMPILER, *args], input=stdin.encode(), capture_output=True, timeout=155)
    err = result.stderr.decode()
    if reject:
        assert result.returncode == 1, (args, result, err)
        return err
    assert result.returncode == 0, (args, err, result.stdout[-500:])
    return result.stdout.decode()


def authority(root, engine):
    pure = HERE / "authority.vva"
    assert command("run", pure, "--engine", engine, "--grant", "out") == "1\n"
    bad = root / "write.vva"
    bad.write_text(pure.read_text().replace("1 // substitute announce(out)", "announce(out)"))
    diagnostic = command("check", bad, reject=True)
    assert "write.vva:3:5: E_AUTHORITY" in diagnostic and " -> announce -> stdout_write" in diagnostic, diagnostic
    print("pure 1, helper write E_AUTHORITY 3:5 visit -> announce -> stdout_write")


def csv_field(value):
    if value is None:
        return r"\N"
    if isinstance(value, int):
        return str(value)
    if value == r"\N" or any(c in value for c in '",\n\r'):
        return '"' + value.replace('"', '""') + '"'
    return value


def wire(value):
    if value is None:
        return "n"
    if type(value) is int:
        return "i" + str(value)
    assert type(value) is str
    return "t" + value.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


@dataclass
class Case:
    line: str
    columns: list
    rows: list
    ordered: bool
    error: str = ""


class Suite:
    def __init__(self, root):
        self.root = root
        self.cases = []
        self.db = {}

    def dataset(self, name, **tables):
        directory = self.root / name
        directory.mkdir()
        db = self.db[name] = sqlite3.connect(":memory:")
        schema = []
        for table, (decl, rows) in tables.items():
            schema.append(f"{table} {decl}\n")
            fields = [item.split(":") for item in decl.split()]
            cols = ",".join(k + (" integer" if t == "i64" else " text") for k, t in fields)
            db.execute(f"create table {table} ({cols})")
            db.executemany(f"insert into {table} values ({','.join('?' for _ in fields)})", rows)
            data = "".join(",".join(map(csv_field, row)) + "\r\n" for row in rows)
            (directory / f"{table}.csv").write_bytes(data.encode())
        (directory / "schema").write_text("".join(schema))

    def query(self, name, sql, mode="scan", ordered=False):
        cursor = self.db[name].execute(sql)
        cols = [col[0] for col in cursor.description]
        rows = [tuple(map(wire, row)) for row in cursor]
        self.cases.append(Case(f"{name}\t{mode}\t{sql}", cols, rows, ordered))

    def refuse(self, name, sql, error, mode="scan"):
        self.cases.append(Case(f"{name}\t{mode}\t{sql}", [], [], False, error))


def check_frame(case, lines):
    first = next(lines).split("\t")
    if case.error:
        assert first[:2] == ["!", case.error] and len(first) == 3 and first[2].isdigit(), (case, first)
        return
    assert first == ["C", *case.columns], (case.line, case.columns, first)
    rows = []
    while True:
        record = next(lines).split("\t")
        if record == ["E"]:
            break
        assert record[0] == "R", (case.line, record)
        rows.append(tuple(record[1:]))
    expected = case.rows
    if not case.ordered:
        rows, expected = Counter(rows), Counter(expected)
    assert rows == expected, (case.line, rows, expected)


def run(program, engine, root, cases, threads=1):
    batch = "".join(c.line + "\n" for c in cases)
    data = command("run", program, "--engine", engine, "--grant", f"tables={root}",
                   "--grant", "input", "--grant", "out", "--grant", f"threads={threads}", stdin=batch)
    assert data.endswith("\n"), data[-200:]
    lines = iter(data[:-1].split("\n"))
    for case in cases:
        check_frame(case, lines)
    assert next(lines, None) is None


def singles(s):
    decl = "id:i64 label:text score:i64"
    rows = [(1, "", None), (2, "a,b", 0), (3, '航"空', -5), (4, None, 0),
            (5, r"\N", None), (6, "a\nb\tc", 7), (7, "O'Brien", -5), (8, "a,b", 0)]
    s.dataset("one", T=(decl, rows))
    s.dataset("empty", T=(decl, []))
    for sql in [
        "select id, label, score from T order by id",
        "select label as k, score, id from T order by score desc, k asc, id limit 6",
        "select id from T where not (score > 0 or label is null) order by id",
        "select id from T where score is null or score = 0 and label <> '' order by id",
        "select id from T where score < 1 and not score = 0 or label = 'O''Brien' order by id",
        "select id from T where -5 <= score and score != id order by id",
        "select id from T where score is not null and label >= 'a' order by id",
        "select id from T where null = score or not label = NULL order by id",
        "select id from T where 'from' = 'from' order by id limit 0;",
        "select label from T order by label, id",
    ]:
        for name in ("one", "empty"):
            s.query(name, sql, ordered=True)
    s.query("one", "SELECT label FROM T")
    for sql, reason in [
        ("select nope from T", "column"), ("select id from X", "table"),
        ("select id from T where score = '0'", "type"),
        ("select id from T where absent is null", "column"),
        ("select id from T order by missing", "column"),
        ("select * from T", "syntax"), ("select id from T limit -1", "limit"),
        ("select id from T where " + "not " * 17 + "id=1", "depth"),
        ("select id from T where score=9223372036854775808", "integer"),
        ("select id from T where id=0.5", "syntax"),
        ("select id from T where label='oops", "literal"),
        ("select id from T; delete from T", "syntax"),
    ]:
        s.refuse("empty", sql, reason)
    for i, (data, reason) in enumerate([
        (b'1,"bad,0', "quote"), (b'1,b"a,0', "quote"), (b'1,"a"x,0', "delimiter"),
        (b'1,b', "width"), (b'a,x,0', "integer"), (b'\xff', "utf8"),
        (b'1,x,0\n' * 129, "rows"), (b'a' * 65537, "bytes"),
    ]):
        name = f"bad{i}"
        s.dataset(name, T=(decl, []))
        (s.root / name / "T.csv").write_bytes(data)
        s.refuse(name, "select id from T", reason)


def joins(s):
    left, right = "id:i64 k:i64", "k:i64 v:text"
    s.dataset("ghost", L=(left, [(1, None), (2, 7)]), R=(right, [(None, "ghost"), (7, "ok")]))
    sql = "SELECT L.id, R.v FROM L LEFT JOIN R ON L.k = R.k ORDER BY L.id"
    s.query("ghost", sql, "hash", ordered=True)
    witness = s.cases[-1]
    s.query("ghost", sql, "nested", ordered=True)
    for i, a in enumerate([[], [(1, None), (2, 0), (3, 7), (4, 7), (5, 10)]]):
        for j, b in enumerate([[], [(None, "ghost"), (7, "b"), (7, "b"), (7, ""), (0, None), (9, "x")]]):
            name = f"j{i}{j}"
            s.dataset(name, L=(left, a), R=(right, b))
            for mode in ("nested", "hash"):
                for query in [
                    "select a.id, b.v from L as a inner join R b on b.k=a.k",
                    "select a.id, b.v from L a left join R b on a.k=b.k where b.v is null",
                    "select a.id, b.v from L a left join R b on a.k=b.k where b.v <> ''",
                    "select a.id, b.id as other from L a join L b on a.k=b.k",
                    "select x.v, y.k from R x left join R y on x.v=y.v",
                ]:
                    s.query(name, query, mode)
    for query, reason in [
        ("select k from L join R on L.k=R.k", "ambiguous"),
        ("select L.id from L a join R on a.k=R.k", "column"),
        ("select x.id from L x join R x on x.k=x.k", "alias"),
        ("select L.id from L join R on L.k=R.v", "type"),
        ("select L.id from L join R on L.k=L.id", "sides"),
        ("select L.id from L join R on L.k<R.k", "syntax"),
        ("select L.id from L cross join R", "syntax"),
        ("select L.id from L join R on L.k=R.k join L b on b.k=R.k", "syntax"),
    ]:
        s.refuse("j00", query, reason, "hash")
    return witness


def aggregates(s):
    s.dataset("groups", X=("k:i64 v:i64 t:text", [
        (None, 5, "aa"), (1, None, None), (2, -8, "旅"), (2, -8, "z"),
        (None, 6, "aa"), (1, None, ""), (2, None, "z")]))
    for query in [
        "select count(*), COUNT(v), SUM(v), min(v), MAX(v), min(t), max(t) from X",
        "select k, count(*) as n, count(v), sum(v), min(t), max(t) from X group by k order by n desc, k",
        "select k, t, count(*) as n, sum(v) as s from X group by k,t order by s, t, k",
        "select k from X group by k having COUNT(v) = 0 order by k",
        "select k, sum(v) as s from X group by k having s is not null order by s,k",
        "select k, min(t) as low from X group by k having min(t) < 'x' order by k",
        "select k from X group by k order by k",
        "select count(*) from X where v > 20 having count(*) > 0",
        "select SUM(v) from X where v > 20 having SUM(v) is null",
    ]:
        s.query("groups", query, ordered=True)
    for query in [
        "select count(*), count(id), sum(score), min(label), max(score) from T",
        "select label, count(*) from T group by label",
    ]:
        s.query("empty", query)
    for mode in ("nested", "hash"):
        for suffix in ("", " where R.v is null", " where R.v='b'"):
            s.query("j11", "select L.id, count(*) as n, count(R.k) as matches, sum(R.k) as k "
                    "from L left join R on L.k=R.k" + suffix + " group by L.id order by L.id",
                    mode, ordered=True)
    for sql, reason in [
        ("select id, count(*) from T", "ungrouped"),
        ("select score from T group by label", "ungrouped"),
        ("select count(*) from T order by label", "ungrouped"),
        ("select sum(label) from T", "type"),
        ("select avg(score) from T", "function"),
        ("select count(*) from T group by id, label, score", "syntax"),
        ("select count(*) from T having count(*) = '1'", "type"),
        ("select count(missing) from T", "column"),
    ]:
        s.refuse("empty", sql, reason)
    for i, nums in enumerate([[(2**63 - 1,), (1,)], [(-2**63,), (-1,)]]):
        name = f"overflow{i}"
        s.dataset(name, T=("v:i64", nums))
        s.refuse(name, "select sum(v) from T", "overflow")
        s.query(name, "select min(v), max(v) from T")
    # Compare multiplicity with SQLite for ties, then test stability against input ordinals.
    s.query("one", "select id from T order by score")
    stable = s.cases[-1]
    s.cases.append(Case(stable.line, ["id"], [(wire(i),) for i in (1, 5, 3, 7, 2, 4, 8, 6)], True))


def wrong_version(root, engine, witness):
    scratch = root / "mutant"
    scratch.mkdir()
    for source in HERE.glob("*.vva"):
        shutil.copyfile(source, scratch / source.name)
    path = scratch / "join.vva"
    source = path.read_text()
    guard = "if probe.kind != NULL {"
    assert source.count(guard) == 1
    path.write_text(source.replace(guard, "if true {"))
    program = emit(scratch / "main.vva", root / "wrong.vvair")
    try:
        run(program, engine, root, [witness])
    except AssertionError as failure:
        assert failure.args == ((witness.line, [("i1", "tghost"), ("i2", "tok")],
                                 [("i1", "n"), ("i2", "tok")]),), failure
        print("hash correct (1,NULL) (2,ok), caught mutant (1,ghost) (2,ok)")
    else:
        raise AssertionError("mutant escaped")


def emit(source, dest):
    command("ir", source, "--no-store", "-o", dest)
    assert dest.read_bytes().startswith(b"valvalia-ir 1")
    return dest


def main():
    args = argparse.ArgumentParser()
    args.add_argument("engine", choices=["interpreter", "native"])
    args.add_argument("--through", type=int, choices=range(1, 4), required=True)
    opt = args.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target", prefix="rowquery-") as tmp:
        root = Path(tmp)
        suite = Suite(root)
        singles(suite)
        if opt.through >= 2:
            witness = joins(suite)
        if opt.through >= 3:
            aggregates(suite)
        print(f"{opt.engine} through {opt.through} expected {len(suite.cases)} frames and authority pair", flush=True)
        authority(root, opt.engine)
        ir = emit(HERE / "main.vva", root / "main.vvair")
        run(ir, opt.engine, root, suite.cases)
        if opt.through >= 2:
            wrong_version(root, opt.engine, witness)
        print(f"complete {len(suite.cases)} frames and authority pair")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("failed, incomplete suite", repr(error)[:400])
        raise
