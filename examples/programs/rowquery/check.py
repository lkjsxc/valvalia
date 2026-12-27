"""Independent typed fixture generator, SQLite oracle and local rejection tests."""
import argparse
import more
from collections import Counter
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import tempfile

HERE = Path(__file__).parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def command(*args, stdin="", reject=False):
    with subprocess.Popen([COMPILER, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as result:
        try:
            stdout, stderr = result.communicate(stdin.encode(), timeout=900)
        except subprocess.TimeoutExpired:
            os.killpg(result.pid, signal.SIGKILL)
            result.communicate()
            raise
    err = stderr.decode()
    if reject:
        assert result.returncode == 1, (args, result, err)
        return err
    assert result.returncode == 0, (args, err, stdout[-500:])
    return stdout.decode()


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
    explanation: dict | None = None
    offset: int | None = None
    meta: dict | None = None
    cid: str = ""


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

    def query(self, name, sql, mode="scan", ordered=False, params=(), reuse=False, explanation=None):
        cursor = self.db[name].execute(sql, params)
        cols = [col[0] for col in cursor.description]
        rows = [tuple(map(wire, row)) for row in cursor]
        line = "\t".join([name, mode, "=" if reuse else sql, *map(wire, params)])
        self.cases.append(Case(line, cols, rows, ordered, explanation=explanation))

    def refuse(self, name, sql, error, mode="scan"):
        self.cases.append(Case(f"{name}\t{mode}\t{sql}", [], [], False, error))


def check_frame(case, lines):
    first = next(lines).split("\t")
    if case.error:
        if case.offset is not None:
            assert first[2] == str(case.offset), (case, first)
        if case.error == "intermediate":
            assert first == ["!", "intermediate", "4096"], first
        assert first[:2] == ["!", case.error] and len(first) == 3 and first[2].isdigit(), (case, first)
        return
    assert first == ["C", *case.columns], (case.line, case.columns, first)
    rows = []
    while True:
        record = next(lines).split("\t")
        if record[0] == "E":
            break
        assert record[0] == "R", (case.line, record)
        rows.append(tuple(record[1:]))
    expected = case.rows
    if not case.ordered:
        rows, expected = Counter(rows), Counter(expected)
    assert rows == expected, (case.line, rows, expected)
    counters = dict(field.split("=", 1) for field in record[1:])
    if case.meta:
        assert case.meta.items() <= counters.items(), (case.line, counters, case.meta)
    keys = set("scan join reduce order reuse left right unmatched extra joined kept groups visible emitted".split())
    if "+" in counters["join"]:
        keys.update(("first", "third", "unmatched2", "extra2"))
    if "frame_peak" in counters:
        keys.add("frame_peak")
    if "window_runs" in counters:
        keys.update(("window_runs", "window_bytes"))
    if "runs" in counters or "group_runs" in counters or "window_runs" in counters:
        keys.add("merge_bytes")
    if "runs" in counters:
        keys.update(("runs", "bytes"))
    if "group_runs" in counters:
        keys.update(("group_runs", "group_bytes"))
    if case.line.startswith("@"):
        keys.add("generation")
    if case.line.split("\t")[2].startswith(":"):
        keys.add("statement")
    if " union all " in case.line.lower() or "union_rows" in counters:
        keys.add("union_rows")
    assert set(counters) == keys and len(record) == len(keys) + 1, (case.line, counters)
    assert int(counters["emitted"]) == len(case.rows), counters
    mode = case.line.split("\t")[1].removeprefix("large-")
    assert counters["scan"] == ("split" if mode.startswith("split-") else "serial")
    join = mode.removeprefix("split-")
    if join == "scan":
        assert counters["join"] == "none"
    else:
        assert counters["join"].startswith(join.split("+")[0] + "-")
    if case.explanation is not None:
        assert record[1:] == [f"{k}={v}" for k, v in case.explanation.items()], (case.line, counters, case.explanation)


def run(program, engine, root, cases, threads=1, progress=None):
    batch = "".join(c.line + "\n" for c in cases)
    data = command("run", program, "--engine", engine, "--grant", f"tables={root}",
                   "--grant", "input", "--grant", "out", "--grant", f"threads={threads}", stdin=batch)
    assert data.endswith("\n"), data[-200:]
    lines = iter(data[:-1].split("\n"))
    for case in cases:
        check_frame(case, lines)
        if progress is not None:
            progress["done"].append(case.cid + ("-wide" if threads == 2 else ""))
    assert next(lines, None) is None


def basic(s):
    decl = "id:i64 label:text score:i64"
    rows = [(1, "", None), (2, "a,b", 0), (3, '航"空', -5), (4, None, 0),
            (5, r"\N", None), (6, "a\nb\tc", 7), (7, "O'Brien", -5), (8, "a,b", 0)]
    s.dataset("one", T=(decl, rows))
    s.dataset("empty", T=(decl, []))


def singles(s):
    decl = "id:i64 label:text score:i64"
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
        ("select L.id from L join R on L.k=R.k join L b on b.k=R.k", "mode"),
    ]:
        s.refuse("j00", query, reason, "hash")
    return witness


def groups(s):
    s.dataset("groups", X=("k:i64 v:i64 t:text", [
        (None, 5, "aa"), (1, None, None), (2, -8, "旅"), (2, -8, "z"),
        (None, 6, "aa"), (1, None, ""), (2, None, "z")]))


def aggregates(s):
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


def counters(mode, left, right, cutoff, minimum, reused):
    # Count from typed inputs independently of both SQLite and the engine.
    joined = []
    extra = missing = 0
    for i, key in left:
        hits = [n for k, n in right if k is not None and k == key]
        if not hits:
            missing += 1
        else:
            extra += len(hits) - 1
        for value in hits or [None]:
            joined.append((i, value))
    kept = [(i, v) for i, v in joined if v is None or v >= cutoff]
    groups = Counter(i for i, _ in kept)
    visible = sum(n >= minimum for n in groups.values())
    return dict(scan="split" if mode.startswith("split-") else "serial",
                join=mode.removeprefix("split-") + "-left", reduce="group", order=2,
                reuse=int(reused), left=len(left), right=len(right), unmatched=missing, extra=extra,
                joined=len(joined), kept=len(kept), groups=len(groups), visible=visible,
                emitted=min(2, visible))


def prepared(s):
    a = [(1, None), (2, 7), (3, 0), (4, 8), (5, 7)]
    b = [(7, 9), (7, 1), (None, 9), (0, 5)]
    c = [(8, 17), (2, 77), (3, 7)]
    d = [(17, 100), (17, 30), (77, 5)]
    for name, left, right in [("old", a, b), ("new", c, d)]:
        s.dataset(name, L=("id:i64 k:i64", left), R=("k:i64 v:i64", right))
    s.dataset("changed", L=("id:i64 k:i64", []), R=("k:i64 v:text", []))
    s.dataset("renamed", L=("id:i64 k:i64", []), R=("k:i64 other:i64", []))
    sql = ("select ? as tag, L.id, count(*) as n, sum(R.v) as total from L left join R "
           "on L.k=R.k where R.v >= ? or R.v is null group by L.id having count(*) >= ? "
           "order by n desc,L.id limit 2")
    start = len(s.cases)
    for mode in ("hash", "split-hash", "nested", "split-nested"):
        for name, x, y, label, cutoff, minimum, reuse in [
            ("old", a, b, "first", 0, 2, False),
            ("old", a, b, "2\t\\\n", 4, 1, True),
            ("new", c, d, "旅", 9, 1, True),
        ]:
            explanation = counters(mode, x, y, cutoff, minimum, reuse)
            s.query(name, sql, mode, True, (label, cutoff, minimum), reuse, explanation)
    for mode in ("scan", "split-scan"):
        s.query("one", "select id, label from T where ? <= id order by id", mode, True, (2,))
        s.query("one", "select id, label from T where ? <= id order by id", mode, True, (None,), True)
        # Input order is a separate operator invariant on this otherwise unordered query.
        s.query("one", "select id from T", mode)
        s.cases.append(Case(s.cases[-1].line, ["id"], [(wire(i),) for i in range(1, 9)], True))
    small = s.cases[start:]
    s.query("old", sql, "hash", True, ("a", 0, 1))
    for name in ("changed", "renamed", "one"):
        s.refuse(name, "=\ttb\ti0\ti1", "schema_change", "hash")
    s.refuse("new", "=\ttb\ti0\ti1", "mode", "nested")
    s.refuse("old", "=\ti1\ti0\ti1", "parameter_type", "hash")
    s.refuse("old", "=\ttb\ti1", "arity", "hash")
    s.query("new", sql, "hash", True, (None, 1, 1), True)
    s.query("one", "select id from T where label = ? order by id", "scan", True, (r"\N",))
    s.query("one", "select id from T where label = ? order by id", "scan", True, ("",), True)
    s.refuse("empty", "select id from T where id = ?\tt1", "parameter_type")
    s.refuse("empty", "select id from T where ? is null\tn", "infer")
    s.refuse("empty", "select ? from T\tn", "infer")
    s.refuse("empty", "select id from T where ? = ?\ti1\ti2", "infer")
    s.refuse("empty", "select id from T where label = ?\tt\\x", "escape")
    return small


def boundaries(s):
    pairs = [(a, b) for a in [0, 1, None] for b in [0, 1, None]]
    s.dataset("logic", T=("id:i64 a:i64 b:i64", [(i, *ab) for i, ab in enumerate(pairs)]))
    for op in ("and", "or"):
        for prefix in ("", "not "):
            s.query("logic", f"select id from T where {prefix}(a=1 {op} b=1) order by id", ordered=True)
    s.dataset("fields", T=("id:i64 v:text", [(1, ""), (2, ""), (3, None), (4, r"\N")]))
    (s.root / "fields" / "T.csv").write_bytes(b'1,\n2,""\n3,\\N\n4,"\\N"')
    s.query("fields", "select id, v from T order by id", ordered=True)
    s.refuse("empty", "select id from T" + " " * 4096, "sql")
    s.refuse("empty", "select id from T where " + "id=1 or " * 64 + "id=1", "tokens")
    s.refuse("empty", "select id from T where id = 1and id = 1", "token")
    s.refuse("empty", "select id from T\rwhere id=1", "frame")
    s.refuse("empty", "select id from T limit 4097", "limit")
    s.refuse("empty", "select id from T" + "\ti1" * 17, "parameters")
    s.refuse("empty", "select id from T where " + "(" * 17 + "id=1" + ")" * 17, "depth")
    s.query("one", "select id from T where " + "(" * 16 + "id=1" + ")" * 16)
    s.dataset("fifth", **{name: ("k:i64", []) for name in "ABCDE"})
    s.refuse("fifth", "select k from A", "tables")
    s.dataset("wide", T=(" ".join(f"c{i}:i64" for i in range(9)), []))
    s.refuse("wide", "select c0 from T", "schema")
    s.dataset("full", T=("k:i64", [(i,) for i in range(128)]))
    s.query("full", "select count(*) from T")


def budget(s):
    for name, n in [("fits", 64), ("over", 65)]:
        s.dataset(name, A=("k:i64", [(0,)] * n), B=("k:i64", [(0,)] * 64))
    s.query("fits", "select count(*) from A join B on A.k=B.k", "hash")
    exact = [(0,)] * 64 + [(1,)]
    s.dataset("oneover", A=("k:i64", exact), B=("k:i64", exact))
    s.refuse("oneover", "select A.k from A join B on A.k=B.k where A.k>1 limit 0",
             "intermediate", "hash")
    for mode in ("hash", "nested"):
        s.refuse("over", "select A.k from A join B on A.k=B.k where A.k>0 limit 0", "intermediate", mode)
    s.query("one", "select count(*) from T")


def views(root, engine):
    program = emit(HERE / "views.vva", root / "views.vvair")
    data = command("run", program, "--engine", engine, "--grant", f"tables={HERE / 'fixtures'}",
                   "--grant", "out", "--grant", "threads=2")
    assert data == "alpha, beta ok 17\nalpha, beta failed 6\n旅 ok 8\nalpha, beta ok v1 17\n", data
    print("views after plan and parameter drop, three origins, sorted buffers dropped and data reopened")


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


# Stable stage-local frame numbers. Control IDs name independently checked
# batches (including their negative cases), counted separately from frames.
FRAMES = {1: 41, 2: 50, 3: 31, 4: 56, 5: 11, 6: 22, 7: 27, 8: 18, 9: 14,
          10: 14, 11: 22, 12: 4, 14: 8, 15: 4, 16: 7, 19: 8}
WIDE = {4: range(1, 21), 6: [17], 7: range(1, 5)}
CONTROLS = {
    38: "counting",
    37: "retirement",
    36: "ties",
    35: "contracts",
    34: "sealed",
    33: "parallel",
    32: "late",
    31: "lazy",
    30: "captured",
    29: "common",
    28: "compact",
    1: "authority", 2: "wrong-join", 4: "views", 5: "splits", 6: "ceiling",
    7: "wrong-counts", 8: "spills", 9: "switch", 10: "workbook",
    12: "external reconcile", 13: "continuation", 14: "aggregate", 15: "borrowed",
    17: "pairwise", 18: "partitioned", 19: "windows", 20: "race", 21: "recovery",
    22: "audit", 23: "ranked", 24: "retired examples", 25: "inventory", 26: "ack", 27: "bounded",
}
SAMPLE = {"1.1", "1.17", "1.22"}
LAST = 38


def inventory(stages):
    ids = set(SAMPLE)
    for n in stages:
        ids.update(f"{n}.{i}" for i in range(1, FRAMES.get(n, 0)+1))
        ids.update(f"{n}.{i}-wide" for i in WIDE.get(n, []))
        ids.update(CONTROLS.get(n, "").split())
    return ids


def account(expected, done):
    actual = set(done)
    assert len(done) == len(actual) and actual == expected, (expected-actual, actual-expected, len(done))


def selection_test():
    old = inventory(range(1, 25))
    assert sum("." in name for name in old) == 362 and len(old) == 385
    all_ids = inventory(range(1, LAST+1))
    assert all_ids == old | set("inventory ack bounded compact common captured lazy late parallel sealed contracts ties retirement counting".split())
    assert all_ids == set.union(*(inventory([n]) for n in range(1, LAST+1)))
    assert inventory([25]) == SAMPLE | {"inventory"}
    try:
        account(all_ids, all_ids - {"1.17"})
    except AssertionError as error:
        assert error.args[0][0] == {"1.17"}
    else:
        raise AssertionError("omitted boundary escaped accounting")


def sample(s):
    s.query("one", "select id, label, score from T order by id", ordered=True)
    s.query("one", "select id from T where 'from' = 'from' order by id limit 0;", ordered=True)
    s.refuse("empty", "select nope from T", "column")
    for case, n in zip(s.cases, (1, 17, 22), strict=True):
        case.cid = f"1.{n}"


def exercise(s, engine, stages, progress):
    import advanced
    import recovery
    root = s.root
    done = progress["done"]

    def check(name, fn, *args):
        fn(*args)
        done.append(name)

    basic(s)
    if 1 not in stages:
        sample(s)
    if 2 not in stages and stages & {3, 7}:
        s.dataset("j11", L=("id:i64 k:i64", [(1, None), (2, 0), (3, 7), (4, 7), (5, 10)]),
                  R=("k:i64 v:text", [(None, "ghost"), (7, "b"), (7, "b"), (7, ""), (0, None), (9, "x")]))
    if 7 in stages and 3 not in stages:
        groups(s)
        more.chain_data(s)
    if 11 in stages and 4 not in stages:
        s.dataset("full", T=("k:i64", [(i,) for i in range(128)]))
        s.dataset("many", T=("id:i64 v:text", [(i, None) for i in range(512)]))
    small = []
    for n in sorted(stages):
        start = len(s.cases)
        if n == 1:
            singles(s)
        elif n == 2:
            witness = joins(s)
        elif n == 3:
            groups(s)
            aggregates(s)
        elif n == 4:
            small = prepared(s)
            boundaries(s)
            budget(s)
        elif n == 5:
            more.stream(s)
            check("splits", more.splits, command, engine)
        elif n == 6:
            more.chains(s)
            check("ceiling", more.ceiling, command, HERE, root, engine)
            small.append(s.cases[-6])
        elif n == 7:
            counts = more.distinct(s)
            small.extend(counts)
        elif n == 8:
            pages = more.pages(s)
        elif n == 9:
            more.generations(s)
            check("switch", more.switch, HERE, root, engine)
        elif n == 10:
            import peer
            check("workbook", peer.workbook, s, engine, command, more.snapshot)
        elif n == 11:
            more.unions(s)
        elif n == 12:
            outside, data = more.external(s)
            reconciliation = more.reconcile(s)
        elif n == 14:
            totals = advanced.totals(s)
        elif n == 15:
            borrowed = advanced.borrowed(s)
        elif n == 16:
            advanced.predicates(s, wire)
        elif n == 19:
            windows = advanced.windows(s)
        for i, case in enumerate(s.cases[start:], 1):
            case.cid = f"{n}.{i}"

    if 1 in stages:
        check("authority", authority, root, engine)
        reference = Suite(root)
        reference.db = s.db
        sample(reference)
        assert [c for c in s.cases if c.cid in SAMPLE] == reference.cases
    ir = emit(HERE / "main.vva", root / "main.vvair")
    before = more.snapshot(root)
    run(ir, engine, root, s.cases, progress=progress)
    if small:
        run(ir, engine, root, small, threads=2, progress=progress)
    assert before == more.snapshot(root)
    if 4 in stages:
        check("views", views, root, engine)
    if 2 in stages:
        check("wrong-join", wrong_version, root, engine, witness)
    if 7 in stages:
        check("wrong-counts", more.wrong_counts, HERE, root, engine, counts, emit, run)
    if 8 in stages:
        check("spills", more.spills, HERE, root, engine, pages, emit, command, check_frame)
    elif stages & {12, 13, 14, 15, 17, 18, 19, 22, 23, 24}:
        emit(HERE / "spill.vva", root / "spill.vvair")
    if 12 in stages:
        check("external", more.external_check, root, engine, outside, data, command, check_frame)
        check("reconcile", more.reconcile_check, root, engine, reconciliation, command, check_frame)
    if 13 in stages:
        check("continuation", advanced.continuation, HERE, root, engine, emit, command)
    if 14 in stages:
        check("aggregate", advanced.aggregate, HERE, root, engine, command, check_frame, totals)
    if 15 in stages:
        check("borrowed", advanced.check_borrowed, root, engine, command, check_frame, borrowed)
    if 17 in stages:
        check("pairwise", advanced.pairwise, s, engine, command)
    if 18 in stages:
        check("partitioned", advanced.partitioned, s, engine, command, wire)
    if 19 in stages:
        check("windows", advanced.window_check, s, engine, command, check_frame, windows)
    if 20 in stages:
        import race
        check("race", race.compete, HERE, s, engine, command, emit)
    if 21 in stages:
        check("recovery", recovery.check, HERE, s, engine, command, emit)
    if 22 in stages:
        import audit
        if 10 not in stages:
            import peer
            peer.workbook(s, engine, command, more.snapshot, audit_only=True)
        check("audit", audit.compare, s, engine, command, check_frame, wire)
    if 23 in stages:
        check("ranked", advanced.ranked, s, engine, command, wire)
    if 24 in stages:
        if 21 not in stages:
            emit(HERE / "material.vva", root / "material.vvair")
        check("retired", recovery.retired, s, engine, command, wire)
        check("examples", advanced.examples, HERE, root, engine, command)
    if 25 in stages:
        check("inventory", selection_test)
    if 26 in stages:
        if 21 not in stages:
            emit(HERE / "material.vva", root / "material.vvair")
        check("ack", recovery.ack, HERE, root, engine, command)
    if 27 in stages:
        import continuation
        check("bounded", continuation.bounded, HERE, s, engine, command, emit, wire)
    if 28 in stages:
        import continuation
        check("compact", continuation.compact, HERE, s, engine, command, emit, wire)
    if 29 in stages:
        import continuation
        check("common", continuation.common, HERE, s, engine, command, emit, wire)
    if 30 in stages:
        import continuation
        check("captured", continuation.captured, HERE, s, engine, command, emit, wire)
    if 31 in stages:
        import continuation
        check("lazy", continuation.lazy, HERE, s, engine, command, emit, wire)
    if 32 in stages:
        import continuation
        check("late", continuation.late, HERE, s, engine, command, emit, wire)
    if 33 in stages:
        import continuation
        check("parallel", continuation.parallel, HERE, s, engine, command, emit, wire)
    if 34 in stages:
        import continuation
        check("sealed", continuation.sealed, HERE, s, engine, command, emit, wire)
    if 35 in stages:
        import continuation
        check("contracts", continuation.contracts, HERE, s, engine, command, emit, wire)
    if 36 in stages:
        import continuation
        check("ties", continuation.ties, HERE, s, engine, command, emit, wire)
    if 37 in stages:
        import continuation
        check("retirement", continuation.retirement, HERE, s, engine, command, emit, wire)
    if 38 in stages:
        import continuation
        check("counting", continuation.counting, HERE, s, engine, command, emit, wire)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("engine", choices=["interpreter", "native"])
    mode = args.add_mutually_exclusive_group(required=True)
    for flag in ["--through", "--stage"]:
        mode.add_argument(flag, type=int, choices=range(1, LAST+1))
    opt = args.parse_args()
    stages = {opt.stage} if opt.stage else set(range(1, opt.through+1))
    expected = inventory(stages)
    done = []
    scope = f"{opt.engine} " + (f"stage {opt.stage}" if opt.stage else f"through {opt.through}")
    print(scope, "expected", len(expected), "IDs", flush=True)
    Path("target").mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir="target", prefix="rowquery-") as tmp:
            exercise(Suite(Path(tmp)), opt.engine, stages, {"done": done})
            account(expected, done)
    except Exception as error:
        print(scope, f"failed {len(done)}/{len(expected)} results", repr(error)[:400])
        raise
    print(scope, f"complete {len(done)}/{len(expected)} results", sum("." in x for x in done), "frames")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("checks require Python assertions")
    main()
