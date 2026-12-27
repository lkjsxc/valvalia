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


def ceiling(command, here, root, engine):
    pure = here / "ceiling.vva"
    assert command("run", pure, "--engine", engine, "--grant", "out") == "2\n"
    bad = root / "trace.vva"
    bad.write_text(pure.read_text().replace("left == right // replace with trace", "trace(out, left, right)"))
    err = command("check", bad, reject=True)
    assert "trace.vva:3:5: E_AUTHORITY" in err and " -> trace -> stdout_write" in err, err
    print("pure 2, E_AUTHORITY 3:5 accept -> trace -> stdout_write")
