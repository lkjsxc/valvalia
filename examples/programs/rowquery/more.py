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
