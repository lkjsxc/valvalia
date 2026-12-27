"""Continuation fixtures. SQL results come from typed rows in SQLite."""
from pathlib import Path


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def stream(s):
    decl = "id:i64 v:text"
    rows = [(i, [None, "", "旅", 'a,"b\nc', r"\N"][i % 5]) for i in range(512)]
    s.dataset("many", T=(decl, rows))
    s.query("many", "select id,v from T order by id", "large-scan", True)
    s.refuse("many", "select id from T", "rows")
    s.dataset("toomany", T=(decl, rows + [(512, None)]))
    s.refuse("toomany", "select id from T", "rows", "large-scan")
    for n in (65536, 131072):
        mode = "large-scan" if n > 65536 else "scan"
        for extra in (0, 1):
            name = f"size{n}_{extra}"
            s.dataset(name, T=(decl, [(1, "z" * (n + extra - 4))]))
            assert (s.root / name / "T.csv").stat().st_size == n + extra
            if extra:
                s.refuse(name, "select id from T", "bytes", mode)
                s.cases[-1].offset = n
            else:
                s.query(name, "select id from T where v > 'y'", mode)
    prefix = b"1," + b"x" * 4097 + b"\n"
    for i, (bad, op, offset) in enumerate([(b'2,"x', "quote", 2), (b"2,x\xff", "utf8", 3),
                                           (b'2,"x"x', "delimiter", 5), (b'q,a', "integer", 0)]):
        name = f"offset{i}"
        s.dataset(name, T=(decl, []))
        (s.root / name / "T.csv").write_bytes(prefix + bad)
        s.refuse(name, "select id from T", op)
        s.cases[-1].offset = len(prefix) + offset


def splits(command, engine):
    count = len('1,"旅\n""x"\r\n2,\\N\n3,""\n4,"\\N"'.encode()) + 1
    data = command("run", Path(__file__).with_name("splits.vva"), "--engine", engine)
    assert data == f"{count}\n", data
    print(f"complete {count}/{count} CSV partitions")


def chain_data(s):
    a = [(1, 7), (2, 9), (3, None), (4, 2)]
    b = [(7, "x"), (7, "x"), (7, "z"), (2, "u"), (None, "bad")]
    c = [("x", 1), ("x", 2), ("z", 0), (None, 99)]
    s.dataset("chain", A=("id:i64 k:i64", a), B=("k:i64 tag:text", b), C=("tag:text n:i64", c))
    return a, b, c


def chains(s):
    a, b, c = chain_data(s)
    for first, second in [("inner", "left"), ("left", "left"), ("left", "inner"), ("inner", "inner")]:
        prefix = []
        missing = extra = missing2 = extra2 = joined = kept = 0
        for _, k in a:
            tags = [tag for key, tag in b if key is not None and key == k]
            missing += not tags
            extra += max(0, len(tags) - 1)
            prefix.extend(tags or ([None] if first == "left" else []))
        for tag in prefix:
            hits = [v for key, v in c if key is not None and key == tag]
            missing2 += not hits
            extra2 += max(0, len(hits) - 1)
            for v in hits or ([None] if second == "left" else []):
                joined += 1
                kept += v != 0
        for x in ("nested", "hash"):
            for y in ("nested", "hash"):
                sql = (f"select a.id,b.tag,c.n from A a {first} join B b on b.k=a.k "
                       f"{second} join C c on b.tag=c.tag where c.n<>0 or c.n is null order by a.id,b.tag,c.n")
                counts = dict(scan="serial", join=f"{x}-{first}+{y}-{second}", reduce="none", order=3,
                              reuse=0, left=len(a), right=len(b), unmatched=missing, extra=extra,
                              first=len(prefix), third=len(c), unmatched2=missing2, extra2=extra2,
                              joined=joined, kept=kept, groups=0, visible=kept, emitted=kept)
                s.query("chain", sql, x + "+" + y, True, explanation=counts)
    s.query("chain", "select A.id,B.tag,C.n from A left join B on A.k=B.k left join C on C.n=A.id",
            "split-hash+nested")
    for sql, reason in [
        ("select tag from A join B on A.k=B.k join C on B.tag=C.tag", "ambiguous"),
        ("select A.id from A join B on C.tag=B.tag join C on B.tag=C.tag", "column"),
        ("select A.id from A join B on A.k=B.k join C on B.k=A.k", "sides"),
        ("select A.id from A join B on A.k=B.k join C b on A.id=b.n", "alias"),
        ("select A.id from A join B on A.k=B.k join C on B.tag=C.tag join A d on d.id=A.id", "syntax"),
    ]:
        s.refuse("chain", sql, reason, "hash+hash")


def distinct(s):
    data = [("repeated", ["x", "y", "x", None]), ("disjoint", ["x", "y", "z", None])]
    witnesses = []
    for name, values in data:
        s.dataset(name, D=("g:i64 v:text", [(1, v) for v in values]))
        for mode in ("scan", "split-scan"):
            s.query(name, "select count(distinct v),count(v) from D group by g", mode, True)
            witnesses.append(s.cases[-1])
    for mode in ("scan", "split-scan"):
        for sql in [
            "select distinct k,t from X order by k,t",
            "select distinct t from X order by t desc",
            "select k,count(distinct t) as n,count(distinct v) from X group by k order by n desc,k",
            "select k from X group by k having count(distinct t)=1 order by k",
            "select count(distinct v), count(v), sum(v) from X",
        ]:
            s.query("groups", sql, mode, True)
        for sql in ["select distinct id from T", "select count(distinct label) from T",
                    "select id,count(distinct score) from T group by id"]:
            s.query("empty", sql, mode)
        s.query("j11", "select distinct k from L order by k", mode, True)
        s.query("j11", "select count(distinct v) from R where k is null", mode)
    for mode in ("hash+hash", "split-nested+hash"):
        s.query("chain", "select A.id,count(distinct B.tag),count(distinct C.n),count(C.n) from A "
                "left join B on A.k=B.k left join C on C.tag=B.tag group by A.id order by A.id", mode, True)
    s.refuse("empty", "select count(distinct *) from T", "syntax")
    return witnesses


def wrong_counts(here, root, engine, witnesses, emit, run):
    import shutil
    scratch = root / "wrong_counts"
    scratch.mkdir()
    for source in here.glob("*.vva"):
        shutil.copyfile(source, scratch / source.name)
    path = scratch / "group.vva"
    source = path.read_text()
    union = """for value in &b.sets[i] { a.sets[i].insert(*value); }
            a.totals[i].number = a.sets[i].len() as i64;"""
    assert source.count(union) == 1
    path.write_text(source.replace(union, "a.totals[i].number += b.totals[i].number;"))
    program = emit(scratch / "main.vva", root / "wrong_counts.vvair")
    run(program, engine, root, [witnesses[0], *witnesses[2:]])
    bad = witnesses[1]
    try:
        run(program, engine, root, [bad])
    except AssertionError as failure:
        assert failure.args == ((bad.line, [("i3", "i3")], [("i2", "i3")]),), failure
    else:
        raise AssertionError("count mutation escaped")
    print("split x,y,x,NULL caught (3,3) vs (2,3), serial (2,3), both disjoint (3,3)")


def pages(s):
    start = len(s.cases)
    values = [None, 'z', '旅', 'x', 'x', '', 'X', 'x', None, 'a', 'x', 'x', 'x']
    rows = [(i, v, 4) for i, v in enumerate(values)]
    s.dataset("pages", D=("id:i64 v:text k:i64", rows))
    for order in ["v,id", "v desc,id", "k desc", "k"]:
        for suffix in ["", " limit 5 offset 2", " limit 0", " limit 2 offset 4096"]:
            s.query("pages", f"select id,v from D order by {order}{suffix}", ordered=True)
            if order.startswith("k"):
                expected = rows if not suffix else rows[2:7] if "offset 2" in suffix else []
                assert [int(row[0][1:]) for row in s.cases[-1].rows] == [i for i, _, _ in expected]
    s.query("pages", "select id from D order by id limit 1")
    batch = s.cases[start:]
    s.refuse("pages", "select id from D order by id limit 1 offset 4097", "offset")
    return batch


def spills(here, root, engine, batch, emit, command, check_frame):
    import shutil

    def invoke(program, cases, size):
        before = snapshot(root)
        text = command("run", program, "--engine", engine, "--grant", f"tables={root}",
                       "--grant", "input", "--grant", "out", "--grant", "threads=1",
                       "--grant", "scratch", "--grant", "options", "--", str(size),
                       stdin="".join(c.line + "\n" for c in cases))
        assert before == snapshot(root)
        return text

    program = emit(here / "spill.vva", root / "spill.vvair")
    for size in [1, 3, 128]:
        result = invoke(program, batch, size)
        lines = iter(result.rstrip("\n").split("\n"))
        for case in batch:
            check_frame(case, lines)
        assert next(lines, None) is None
        for line in result.splitlines():
            if line.startswith("E\t"):
                if size == 128:
                    assert "runs=" not in line
                else:
                    assert f"\truns={(13+size-1)//size}\tbytes=26\t" in line, line
    for size in [0, 129]:
        assert invoke(program, batch[:1], size) == "!\trun_size\t0\n"
    scratch = root / "incomplete"
    scratch.mkdir()
    for source in here.glob("*.vva"):
        shutil.copyfile(source, scratch / source.name)
    path = scratch / "runs.vva"
    source = path.read_text()
    assert source.count("file.write_all(&bytes)") == 1
    path.write_text(source.replace("file.write_all(&bytes)", "file.write_all(&bytes[..bytes.len() - 1])"))
    bad = emit(scratch / "spill.vva", root / "incomplete.vvair")
    assert invoke(bad, batch[:3], 3) == "!\tincomplete\t21\n" * 3
    print(f"complete {3*len(batch)} page comparisons, two run bounds, three incomplete refusals")


def ceiling(command, here, root, engine):
    pure = here / "ceiling.vva"
    assert command("run", pure, "--engine", engine, "--grant", "out") == "2\n"
    bad = root / "trace.vva"
    bad.write_text(pure.read_text().replace("left == right // replace with trace", "trace(out, left, right)"))
    err = command("check", bad, reject=True)
    assert "trace.vva:3:5: E_AUTHORITY" in err and " -> trace -> stdout_write" in err, err
    print("pure 2, E_AUTHORITY 3:5 accept -> trace -> stdout_write")


def generations(s):
    import shutil
    for i, label in enumerate(["red", "blue", "other"]):
        base = 10 * (i + 1)
        s.dataset(label,
                  L=("id:i64 k:i64", [(base, base+1), (base+5, None)]),
                  R=("k:i64 z:i64", [(base+1, base+2)] * (1 + i)),
                  V=("z:i64 n:" + ("text" if i == 2 else "i64"),
                     [(base+2, "str" if i == 2 else base+3)]))
        directory = s.root / ("catalog" + label)
        directory.mkdir()
        (directory / "CURRENT").write_text(label + "\n")
        shutil.copytree(s.root / label, directory / label)
    cat = s.root / "catalog"
    cat.mkdir()
    for label in ["red", "blue"]:
        shutil.copytree(s.root / label, cat / label)
    (cat / "CURRENT").write_text("red\n")
    mode = "hash+hash"
    sql = ("select L.id,count(distinct V.n),count(R.z),sum(V.n) from L left join R on L.k=R.k "
           "left join V on V.z=R.z where L.id>=? group by L.id order by L.id")

    def named(label, name, reuse, value=0):
        s.query(label, sql, mode, True, (value,))
        case = s.cases[-1]
        identity = "catalog" + label
        statement = ":" + name + ("" if reuse else " " + sql)
        case.line = f"@{identity}\t{mode}\t{statement}\ti{value}"
        case.meta = dict(generation=identity + "/" + label, statement=name, reuse=str(int(reuse)),
                         first=str(2 if label == "red" else 3), joined=str(2 if label == "red" else 3),
                         third="1", unmatched="1", unmatched2="1")
    named("red", "a", False)
    named("blue", "b", False)
    named("blue", "a", True)
    named("red", "b", True, 12)
    s.refuse("@catalogother", ":a\ti1", "schema_change", mode)
    s.refuse("@catalogblue", ":a\tt1", "parameter_type", mode)
    s.refuse("@catalogred", ":a select missing from L", "column", "scan")
    named("red", "a", True)
    named("blue", "c", False)
    named("blue", "d", False)
    s.refuse("@catalogred", ":a\ti0", "unprepared", mode)
    named("red", "b", True)
    s.refuse("red", ":bad-name", "statement")
    (s.root / "red" / "CURRENT").write_text("../blue\n")
    s.refuse("@red", "select id from L", "generation")


def switch(here, root, engine):
    import os
    import signal
    import selectors
    import subprocess
    path = root / "catalog" / "CURRENT"
    before = snapshot(root)
    with subprocess.Popen([os.environ["VALVALIA_COMPILER"], "run", here / "pin.vva",
                           "--engine", engine, "--grant", f"tables={root}", "--grant", "input",
                           "--grant", "out"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as p:
        try:
            with selectors.DefaultSelector() as poll:
                poll.register(p.stdout, selectors.EVENT_READ)
                assert poll.select(180), "pin deadline"
                assert p.stdout.readline() == b"catalog/red\n", "pin handshake"
            tmp = path.with_suffix(".next")
            tmp.write_text("blue\n")
            tmp.replace(path)
            data, err = p.communicate(b"x", timeout=60)
            assert p.returncode == 0 and data == b"10 20\n11 21\n12 22\ncatalog/blue\n", (data, err)
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate()
            path.write_text("red\n")
    assert before == snapshot(root)
    print("complete selector switch, all three sources pinned, next load changed")


def unions(s):
    for mode in ("scan", "split-scan"):
        for sql in [
            "select label as first from T union all select label as second from T",
            "select distinct label from T union all select label from T where label is null",
            "select count(distinct score) from T union all select count(*) from T",
            "select score,label from T where label='union' union all select id,label from T",
        ]:
            s.query("one", sql, mode)
        sql = "select id from T where id>? union all select score from T where id=?"
        s.query("one", sql, mode, params=(6, 2))
        s.query("one", sql, mode, params=(3, 4), reuse=True)
        s.refuse("one", "=\ti2\tt1", "parameter_type", mode)
    for sql, op in [
        ("select label from T union all select id from T", "union_type"),
        ("select id,score from T union all select score from T", "union_width"),
        ("select id from T union select id from T", "syntax"),
        ("select id from T union all select id from T union all select id from T", "syntax"),
        ("select id from T union all select id from T order by id", "compound_order"),
    ]:
        s.refuse("empty", sql, op)
    s.query("full", "select k from T union all select k from T")
    s.refuse("many", "select id from T where id<256 union all select id from T where id=0", "union_rows", "large-scan")
    s.cases[-1].offset = 256
    # Arm order and original ordinals are stronger than SQL multiset equality.
    s.query("one", "select id from T where id>=7 union all select id from T where id<3", "split-scan")
    case = s.cases[-1]
    expected = [(f"i{i}",) for i in (7, 8, 1, 2)]
    assert case.rows == expected
    case.ordered = True
    case.meta = dict(union_rows="2", visible="4", emitted="4")


def external(s):
    data = [(k, v) for v in ("x", None, "旅", "x", "", None) for k in (2, None, 1, 3)]
    s.dataset("outside", Facts=("k:i64 v:text", data))
    start = len(s.cases)
    for sql in [
        "select k,count(distinct v) as n,count(v) from Facts group by k order by k",
        "select k,v,count(*) from Facts group by k,v order by v desc,k",
        "select k,count(distinct v) as n from Facts group by k having n>1 order by k limit 2 offset 1",
        "select k,count(distinct v) as n from Facts group by k order by n",
    ]:
        s.query("outside", sql, "split-scan", ordered=not sql.endswith("by n"))
    return s.cases[start:], data


def external_check(root, engine, batch, data, command, check_frame):
    import sqlite3
    # Cross-check the first SQLite answers with an independently populated
    # database using a different insertion sequence and the same multiset.
    db = sqlite3.connect(":memory:")
    db.execute("create table Facts(k integer,v text)")
    db.executemany("insert into Facts values(?,?)", reversed(data))
    for c in batch:
        rows = list(db.execute(c.line.split("\t")[2]))
        def typed(v):
            return "n" if v is None else ("i" if isinstance(v, int) else "t") + str(v)
        oracle = [tuple(map(typed, row)) for row in rows]
        if c.ordered:
            assert oracle == c.rows
        else:
            assert sorted(oracle) == sorted(c.rows)
            c.rows = [(typed(k), "i3") for k in dict.fromkeys(k for k, _ in data)]
            c.ordered = True
    for size in (1, 3):
        for width in (1, 2):
            before = snapshot(root)
            raw = command("run", root / "spill.vvair", "--engine", engine, "--grant", f"tables={root}",
                          "--grant", "input", "--grant", "out", "--grant", f"threads={width}",
                          "--grant", "scratch", "--grant", "options", "--", str(size),
                          stdin="".join(c.line + "\n" for c in batch))
            assert before == snapshot(root)
            lines = iter(raw.rstrip("\n").split("\n"))
            for c in batch:
                check_frame(c, lines)
            assert next(lines, None) is None
            reports = [line for line in raw.splitlines() if line.startswith("E\t")]
            for report, groups in zip(reports, (4, 16, 4, 4), strict=True):
                assert f"\tgroup_runs={24//size}\tgroup_bytes=48\t" in report, report
                assert f"\truns={(groups+size-1)//size}\tbytes={groups*2}\t" in report, report
    print("complete 16/16 external group frames, two SQLite loads, widths 1/2, run sizes 1/3")


def reconcile(s):
    """The same named plan across immutable generations of a larger export."""
    import shutil
    sql = ("select f.team,count(distinct r.version) as n,count(r.version) as matched "
           "from Facts f left join Vendors v on f.vendor=v.id left join Releases r on v.id=r.vendor "
           "group by f.team order by f.team")
    batch = []
    for generation in [0, 1]:
        name = f"export{generation}"
        facts = [(i % 5, None if i % 17 == 0 else i % 7, "é" * 208) for i in range(160)]
        vendors = [(i,) for i in range(6 - generation)]
        releases = [(i, str(i + generation)) for i in range(5)]
        releases.extend([(0, "0"), (1, None), (0, "0"), (None, "ghost")])
        s.dataset(name, Facts=("team:i64 vendor:i64 notes:text", facts), Vendors=("id:i64", vendors),
                  Releases=("vendor:i64 version:text", releases))
        assert (s.root / name / "Facts.csv").stat().st_size > 65536
        catalog = s.root / f"event{generation}"
        catalog.mkdir()
        (catalog / "CURRENT").write_text(name)
        shutil.copytree(s.root / name, catalog / name)
        mode = "large-split-hash+hash"
        s.query(name, sql, mode, True)
        case = s.cases.pop()
        statement = ":report " + sql if generation == 0 else ":report"
        case.line = f"@{catalog.name}\t{mode}\t{statement}"
        first_miss = second_miss = extra = joined = 0
        for _, key, _ in facts:
            exists = (key,) in vendors
            first_miss += not exists
            hits = sum(exists and k == key for k, _ in releases)
            second_miss += not hits
            extra += max(0, hits - 1)
            joined += max(1, hits)
        case.meta = dict(statement="report", generation=catalog.name + "/" + name,
                         reuse=str(generation), first="160", unmatched=str(first_miss),
                         unmatched2=str(second_miss), extra2=str(extra), joined=str(joined),
                         group_runs=str((joined + 31) // 32), group_bytes=str(joined * 2))
        batch.append(case)
    assert batch[0].rows != batch[1].rows
    return batch


def reconcile_check(root, engine, batch, command, check_frame):
    before = snapshot(root)
    raw = command("run", root / "spill.vvair", "--engine", engine, "--grant", f"tables={root}",
                  "--grant", "input", "--grant", "out", "--grant", "threads=2",
                  "--grant", "scratch", "--grant", "options", "--", "32",
                  stdin="".join(c.line + "\n" for c in batch))
    lines = iter(raw.rstrip("\n").split("\n"))
    for c in batch:
        check_frame(c, lines)
    assert next(lines, None) is None and before == snapshot(root)
    print("complete 2/2 replaced 160-row exports, grouped three-way join with 32-row runs")
