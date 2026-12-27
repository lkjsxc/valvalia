"""Checks on the emitted spill entry. SQLite computes logical answers."""
import csv
import os
import shutil
import sqlite3


def invoke(command, program, engine, root, batch, size=1, width=1):
    return command("run", program, "--engine", engine, "--grant", f"tables={root}",
                   "--grant", "input", "--grant", "out", "--grant", f"threads={width}",
                   "--grant", "scratch", "--grant", "options", "--", str(size),
                   stdin="".join(line + "\n" for line in batch))


def frames(text):
    lines = iter(text.split("\n"))
    result = []
    for line in lines:
        if not line:
            assert next(lines, None) is None
            return result
        head, *names = line.split("\t")
        assert head == "C", line
        rows = []
        for record in lines:
            kind, *fields = record.split("\t")
            if kind == "E":
                meta = dict(field.split("=", 1) for field in fields)
                assert len(meta) == len(fields) and int(meta["emitted"]) == len(rows)
                result.append((names, rows, meta))
                break
            assert kind == "R" and len(fields) == len(names), record
            rows.append(tuple(fields))
        else:
            raise AssertionError("missing explanation")
    raise AssertionError("unterminated output")


def publish(catalog, name):
    temp = catalog / ".CURRENT.tmp"
    temp.write_text(name + "\n")
    os.replace(temp, catalog / "CURRENT")


def continuation(here, root, engine, emit, command):
    catalog = root / "ranks"
    catalog.mkdir()
    sql = "select team,count(*) as n from T where v>=? group by team order by n desc"
    request = "@ranks\tpage-scan\t" + sql + " limit 1\ti0"
    oracle = {}
    for name, teams in [("tie", "ABABC"), ("unique", "ABABCA")]:
        directory = catalog / name
        directory.mkdir()
        (directory / "schema").write_text("T team:text v:i64\n")
        with (directory / "T.csv").open("w", newline="") as stream:
            csv.writer(stream).writerows((team, i) for i, team in enumerate(teams))
        db = sqlite3.connect(":memory:")
        db.execute("create table T(team text collate binary, v integer)")
        db.executemany("insert into T values (?,?)", enumerate_pairs(teams))
        oracle[name] = [("t" + team, f"i{n}") for team, n in db.execute(sql + ",min(rowid)", (0,))]
        db.close()

    scratch = root / "value_only"
    scratch.mkdir()
    for path in here.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    path = scratch / "execute.vva"
    source = path.read_text()
    condition = "cmp < 0 || (cmp == 0 && i <= id)"
    assert source.count(condition) == 1
    path.write_text(source.replace(condition, "cmp <= 0"))
    mutant = emit(scratch / "spill.vva", root / "value_only.vvair")
    program = root / "spill.vvair"
    for name, expected in oracle.items():
        publish(catalog, name)
        for entry in [program, mutant]:
            actual = []
            line = request
            for _ in range(3):
                [(cols, rows, meta)] = frames(invoke(command, entry, engine, root, [line]))
                assert cols == ["team", "n"] and len(rows) == 1
                assert meta["runs"] == "3" and meta["group_runs"] == str(sum(int(n[1:]) for _, n in expected))
                actual.extend(rows)
                if "next" not in meta:
                    break
                line = request + "\t" + meta["next"]
                if len(actual) == 1 and name == "tie" and entry == program:
                    saved = line
            assert "next" not in meta
            if entry == mutant and name == "tie":
                assert expected == [("tA", "i2"), ("tB", "i2"), ("tC", "i1")]
                assert actual == [expected[0], expected[2]], actual
            else:
                assert actual == expected, (actual, expected)
        if name == "tie":
            changed = [saved.replace("i0", "i1", 1), saved.replace("desc", "asc", 1),
                       saved.replace("team,", "team as label,", 1)]
            assert invoke(command, program, engine, root, changed) == "!\tstale\t0\n" * 3
    assert invoke(command, program, engine, root, [saved]) == "!\tstale\t0\n"
    print("complete 4/4 cursor walks, tied A B C vs A C, unique A B C, 4 stale refusals")


def enumerate_pairs(teams):
    return [(team, i) for i, team in enumerate(teams)]


def totals(s):
    start = len(s.cases)
    sql = "select k,count(*) as n,count(v) as c,sum(v) as total from T group by k order by k"
    for name, values in [("nil", []), ("absent", [(1, None)] * 4),
                         ("repeat", [(2, 9), (1, 7), (2, -9), (1, 7), (1, None)]),
                         ("late", [(0, 1), (1, 2**63-1), (1, None), (1, 1)])]:
        s.dataset(name, T=("k:i64 v:i64", values))
        for query in [sql, "select count(*) as n,count(v) as c,sum(v) as total from T"]:
            if name == "late":
                s.refuse(name, query, "overflow", "split-scan")
            else:
                s.query(name, query, "split-scan", True)
    return s.cases[start:]


def aggregate(here, root, engine, command, check_frame, cases):
    assert command("run", here / "fold.vva", "--engine", engine, "--grant", "out") == "5\n"
    bad = root / "impure"
    bad.mkdir()
    for name in ["aggregate", "error", "value"]:
        shutil.copyfile(here / f"{name}.vva", bad / f"{name}.vva")
    source = (here / "fold.vva").read_text()
    path = bad / "fold.vva"
    path.write_text(source.replace("Ok(next) // pure", "Ok(trace(&mut self.out, next))"))
    diagnostic = command("check", path, reject=True)
    assert "aggregate.vva:16:5: E_AUTHORITY" in diagnostic and " -> trace -> stdout_write" in diagnostic, diagnostic
    raw = invoke(command, root / "spill.vvair", engine, root, [c.line for c in cases], 2)
    lines = iter(raw.splitlines())
    for case in cases:
        check_frame(case, lines)
    assert next(lines, None) is None
    assert "group_runs=3\tgroup_bytes=10" in raw
    print("complete 8/8 external aggregate frames, fold 5, E_AUTHORITY step -> trace -> stdout_write")


def borrowed(s):
    start = len(s.cases)
    s.dataset("borrowed", A=("k:i64", [(1,), (2,), (1,), (3,)]),
              B=("k:i64 v:text", [(1, "x"), (2, None), (1, ""), (1, "x")]))
    join = " from A left join B on A.k=B.k "
    for mode in ["nested", "split-hash"]:
        s.query("borrowed", "select distinct A.k,B.v,? as note" + join +
                "order by A.k,B.v", mode, True, ("held",))
        s.query("borrowed", "select A.k,count(distinct B.v) as n,count(B.v) as c" + join +
                "group by A.k order by A.k", mode, True)
    return s.cases[start:]


def check_borrowed(root, engine, command, check_frame, cases):
    for size in [1, 3]:
        raw = invoke(command, root / "spill.vvair", engine, root, [c.line for c in cases], size, 2)
        lines = iter(raw.splitlines())
        for case in cases:
            check_frame(case, lines)
        assert next(lines, None) is None
        assert raw.count(f"group_runs={(8+size-1)//size}\tgroup_bytes=16") == 2
    print("complete 8/8 distinct joined pages and cross-run sets")


def predicates(s, wire):
    sql = "select id from T where tag=? and ?<=id order by id"
    for name, base in [("early", 0), ("later", 5)]:
        s.dataset(name, T=("id:i64 tag:text", [(base, "a"), (base+1, "b"), (base+2, "a"), (8, None)]))
        catalog = s.root / ("plan" + name)
        catalog.mkdir()
        shutil.copytree(s.root / name, catalog / name)
        publish(catalog, name)
    bad = s.root / "badplan"
    (bad / "broken").mkdir(parents=True)
    (bad / "broken/schema").write_text("T id:i64 tag:i64\n")
    publish(bad, "broken")  # No CSV. Schema change must win over open failure.
    for i, (name, tag, bound) in enumerate([("early", "a", 0), ("early", "b", 1),
                                           ("later", "a", 6), ("later", None, 5),
                                           ("later", "b", None), ("early", "a", 2)]):
        s.query(name, sql, "split-scan", True, (tag, bound))
        case = s.cases[-1]
        statement = ":owned" + ("" if i else " " + sql)
        case.line = "\t".join(["@plan" + name, "split-scan", statement, wire(tag), wire(bound)])
        case.meta = dict(reuse=str(int(i > 0)), generation="plan" + name + "/" + name)
        if i == 2:
            s.refuse("@badplan", ":owned\tta\ti0", "schema_change", "split-scan")


def pairwise(s, engine, command):
    values = [(i, key) for i, key in enumerate([4, 2, 1, 1, 1, None, 2, 2, 4, 1, 3, 2])]
    s.dataset("pairwise", T=("id:i64 k:i64", values))
    sql = "select id,k from T order by k desc"
    expected = [(f"i{i}", "n" if k is None else f"i{k}") for i, k in
                s.db["pairwise"].execute(sql + " nulls last,rowid")]
    assert expected == [(f"i{i}", "n" if k is None else f"i{k}") for i, k in
                        sorted(values, key=lambda row: (row[1] is None, -(row[1] or 0), row[0]))]
    for size in [1, 3, 5, 6, 12]:
        for width in [1, 2]:
            requests = [f"pairwise\t{mode}\t{sql}" for mode in ["scan", "split-scan"]]
            result = frames(invoke(command, s.root / "spill.vvair", engine, s.root, requests, size, width))
            assert len(result) == 2
            for cols, rows, meta in result:
                assert cols == ["id", "k"] and rows == expected
                runs = (len(values) + size - 1) // size
                if runs == 1:
                    assert "runs" not in meta and "merge_bytes" not in meta
                else:
                    assert int(meta["runs"]) == runs and int(meta["bytes"]) == 24
                    passes = (runs - 1).bit_length() - 1
                    assert int(meta["merge_bytes"]) == passes * 24
    print("complete 20/20 paired sorts, serial and split, widths 1/2, five run sizes")


def partitioned(s, engine, command, wire):
    left = [(i, 0) for i in range(64)] + [(64, None), (65, -1), (66, 1)]
    right = [(i, 0) for i in range(64)] + [(65, 1), (66, 1), (67, None)]
    s.dataset("skew", A=("id:i64 k:i64", left), B=("id:i64 k:i64", right))
    sql = "select A.id,B.id from A left join B on A.k=B.k"
    truth = s.db["skew"].execute(sql + " order by A.rowid,B.rowid").fetchall()
    assert len(truth) == 4100 and truth[-4:] == [(64, None), (65, None), (66, 65), (66, 66)]

    def run(pairs, budget, suffix):
        return command("run", s.root / "spill.vvair", "--engine", engine, "--grant", f"tables={s.root}",
                       "--grant", "input", "--grant", "out", "--grant", "threads=2",
                       "--grant", "scratch", "--grant", "options", "--", "3", str(pairs), str(budget),
                       stdin="skew\tsplit-hash\t" + sql + suffix + "\n")

    [(cols, rows, meta)] = frames(run(4100, 8200, " limit 7 offset 4093"))
    assert cols == ["id", "id"] and rows == [tuple(map(wire, row)) for row in truth[4093:]]
    assert {k: int(meta[k]) for k in ("joined", "unmatched", "extra", "partitions", "join_bytes")} == dict(
        joined=4100, unmatched=2, extra=4033, partitions=8, join_bytes=8200)
    for pairs, budget, reason in [(4099, 8200, "join_rows\t4099"), (4100, 8199, "join_bytes\t8199"),
                                  (8193, 16384, "join_budget\t0"), (8192, 16385, "join_budget\t0")]:
        assert run(pairs, budget, " where A.id<0 limit 0") == f"!\t{reason}\n"
    [(cols, rows, meta)] = frames(run(8192, 16384, " where A.id>=63"))
    assert rows == [tuple(map(wire, row)) for row in truth if row[0] >= 63]
    assert int(meta["kept"]) == 68
    print("complete 6/6 partitioned joins, 4100 pairs, two unmatched, exact and one-short budgets")


def windows(s):
    start = len(s.cases)
    rows = [(1, "a", 2, -4), (2, "a", 1, None), (3, "b", 0, 7), (4, "a", 1, 9),
            (5, None, 1, None), (6, "a", 1, -2), (7, None, 1, 3), (8, "a", None, None)]
    s.dataset("running", T=("id:i64 k:text t:i64 v:i64", rows))
    sql = ("select k,id,row_number() over w as rn,sum(v) over w as acc from T "
           "window w as (partition by k order by t,id rows between unbounded preceding and current row) "
           "order by k,rn")
    for suffix in ["", " limit 3 offset 4", " limit 0"]:
        s.query("running", sql + suffix, "split-scan", True)
    s.query("running", sql.replace("t,id rows", "t rows"), "scan", True)
    assert s.cases[start].rows == s.cases[-1].rows
    assert [row[-1] for row in s.cases[-1].rows] == ["n", "i3", "n", "n", "i9", "i7", "i3", "i7"]
    s.refuse("running", sql.replace("rows between", "range between"), "syntax")
    s.refuse("running", sql.replace("sum(v)", "sum(k)"), "type")
    s.refuse("running", sql.replace("sum(v) over w", "count(*)"), "window")
    s.dataset("overflowing", T=("id:i64 k:text t:i64 v:i64", [(1, "z", 1, 2**63-1), (2, "z", 2, 1)]))
    s.refuse("overflowing", sql + " limit 1", "overflow")
    return s.cases[start:]


def window_check(s, engine, command, check_frame, cases):
    raw = invoke(command, s.root / "spill.vvair", engine, s.root, [c.line for c in cases], 3, 2)
    lines = iter(raw.splitlines())
    for case in cases:
        check_frame(case, lines)
    assert next(lines, None) is None and raw.count("window_runs=3\twindow_bytes=16") == 4
    print("complete 8/8 external ROWS frames with stable ties and late overflow")


def ranked(s, engine, command, wire):
    rows = [(i, key, score) for i, (key, score) in enumerate([
        ("a", 7), ("b", 9), ("a", 9), ("a", 7), ("a", 7), ("b", 9), ("a", 4), (None, None),
        ("a", None), (None, None), ("b", -1), ("a", 4)])]
    s.dataset("ranked", T=("id:i64 k:text score:i64", rows))
    window = " from T window w as (partition by k order by score desc rows between unbounded preceding and current row)"
    projection = "select k,id,score,row_number() over w as rn"
    base = "ranked\tsplit-scan\t" + projection + window + " qualify rank() over w <= "
    keys = "partition by k collate binary order by score desc nulls last"
    oracle = ("select k,id,score,rn from (select k,id,score,row_number() over (" + keys +
              ",id) as rn,rank() over (" + keys + ") as position from T" +
              ") where position<=? order by k collate binary nulls first,rn")
    ks = [1, 2, 3, 5, 4096]
    for size in [1, 3, 5]:
        raw = invoke(command, s.root / "spill.vvair", engine, s.root,
                     [base + str(k) + " order by k,rn" for k in ks], size, 2)
        for k, (names, actual, meta) in zip(ks, frames(raw), strict=True):
            expected = [tuple(map(wire, row)) for row in s.db["ranked"].execute(oracle, (k,))]
            assert names == ["k", "id", "score", "rn"] and actual == expected
            assert int(meta["visible"]) == len(expected) and int(meta["window_runs"]) == (12+size-1)//size
            if k == 2:
                assert [row[1] for row in actual if row[0] == "ta"] == ["i2", "i0", "i3", "i4"]
    for k in ["0", "4097"]:
        assert invoke(command, s.root / "spill.vvair", engine, s.root, [base+k]).startswith("!\ttop_k\t")
    s.dataset("late_rank", T=("k:text score:i64", [("a", 2**63-1), ("a", 1)]))
    late = "late_rank\tscan\tselect k,sum(score) over w as total" + window + " qualify rank() over w <= 1"
    assert invoke(command, s.root / "spill.vvair", engine, s.root, [late]).startswith("!\toverflow\t")
    print("complete 15/15 partition ranks with ties, two invalid bounds, late overflow")


def examples(here, root, engine, command):
    fixtures = here / "fixtures"

    def replay(name):
        return frames(command("run", root / "main.vvair", "--engine", engine, "--grant", f"tables={fixtures}",
                              "--grant", "input", "--grant", "out", "--grant", "threads=2",
                              stdin=(here / name).read_text()))

    demo = replay("demo.tsv")
    lines = (here / "demo.tsv").read_text().splitlines()
    spill = frames(invoke(command, root / "spill.vvair", engine, fixtures, lines, 2))
    assert len(demo) == len(spill) == 12
    assert [f[:2] for f in demo] == [f[:2] for f in spill]
    assert demo[-1][1] == [("i1", "i5", "i1", "i5"), ("i1", "i6", "i2", "i11"),
                           ("i1", "i12", "i3", "i23"), ("i2", "i8", "i1", "i8")]
    assert [page[1] for page in replay("pages.tsv")] == [[("tA", "i2")], [("tB", "i2")]]
    print("complete 12/12 demo frames on both entries and 2/2 tied pages")
