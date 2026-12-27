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


def chains(s):
    a = [(1, 7), (2, 9), (3, None), (4, 2)]
    b = [(7, "x"), (7, "x"), (7, "z"), (2, "u"), (None, "bad")]
    c = [("x", 1), ("x", 2), ("z", 0), (None, 99)]
    s.dataset("chain", A=("id:i64 k:i64", a), B=("k:i64 tag:text", b), C=("tag:text n:i64", c))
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
