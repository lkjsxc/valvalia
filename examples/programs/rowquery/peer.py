"""Exercise unchanged Recalc. Only frame boundaries are handled here."""
from pathlib import Path
import subprocess

PIN = "387024f390a4d8db54e01feae050a144301a8780"


def workbook(s, engine, command, snapshot, audit_only=False):
    peer = s.root / "peer"
    peer.mkdir()
    archive = subprocess.check_output(["git", "archive", PIN, "examples/programs/recalc", "LICENSE", "NOTICE"],
                                      timeout=30)
    subprocess.run(["tar", "-xf", "-", "-C", peer], input=archive, timeout=30, check=True)
    source = peer / "examples/programs/recalc"
    demo = (source / "demo.txt").read_text()
    script = demo.rstrip("\n") + "\n" + (
        "SET,0,C2,11\nDUMP,A1:D4\nUNDO,1\nDUMP,A1:D4\n"
        "SET,2,A2,'\nDUMP,A1:D4\nSET,3,C2,=1/0\nDUMP,A1:D4\n")
    if audit_only:
        script = script.split("SET,2,")[0]
    before = snapshot(peer)
    data = command("run", source / "main.vva", "--engine", engine, "--grant", "input",
                   "--grant", "out", stdin=script)
    assert before == snapshot(peer)
    lines = iter(data.splitlines(keepends=True))
    dumps = []
    for rev in range(3 if audit_only else 5):
        assert next(lines) == f"OK,{rev}\n", data
        dumps.append("".join(next(lines) for _ in range(16)))
        if rev == 0:
            for _ in range(4):
                next(lines)  # demo CSV, outside the DUMP frame
    assert next(lines, None) is None and dumps[0] == dumps[2] != dumps[1]
    if not audit_only:
        assert 'A3,T,"nut ""M6"""\n' in dumps[0] and "A2,T,\n" in dumps[3] and "C2,E," in dumps[4]
    bolt, nut = "bolt, galvanized", 'nut "M6"'
    schema = "item:text qty:i64 price:i64 cost:i64"
    suppliers = [(bolt, 1), (nut, 2), ("", 3)]
    releases = [(1, "a"), (1, "a"), (1, "b"), (2, "a"), (3, "c")]

    def dataset(name, raw, rows):
        s.dataset(name, Stock=(schema, rows), Vendors=("item:text id:i64", suppliers),
                  Versions=("vendor:i64 version:text", releases))
        path = s.root / name
        (path / "Stock.csv").unlink()
        (path / "Stock.dump").write_bytes(raw.encode())
        spec = path / "schema"
        spec.write_text("@dump " + spec.read_text())

    sql = ("select s.item,s.cost,count(distinct r.version) as releases from Stock s "
           "left join Vendors v on v.item=s.item left join Versions r on r.vendor=v.id "
           "group by s.item,s.cost order by s.item")
    for i, price in enumerate([7, 11, 7, 7]):
        name = f"book{i}"
        rows = [(bolt if i < 3 else "", 2, price, 2 * price), (nut, 3, 4, 12),
                ("Total", None, None, 2 * price + 12)]
        dataset(name, dumps[i], rows)
        if audit_only:
            if i == 2:
                return
            continue
        s.query(name, sql, "split-hash+hash", True, reuse=i > 0)
    for i in range(4):
        s.query(f"book{i}", "select item,qty,price,cost from Stock order by item", ordered=True)
    first = dumps[0]
    assert first.encode() == (Path(__file__).parent / "fixtures/book/Stock.dump").read_bytes()
    for i, (raw, op) in enumerate([
        (dumps[4], "cell_error"), (first.replace("B2,N,", "A2,N,"), "address"),
        (first.replace("C3,N,", "C3,T,"), "cell_type"), (first.replace("B4,B,", "B4,B,0"), "cell_type"),
        (first.replace("A1,T,Item", "A1,T,Other"), "header"), (first.split("D4,")[0], "rectangle"),
    ]):
        assert raw != first
        name = f"badbook{i}"
        dataset(name, raw, [])
        s.refuse(name, "select item from Stock", op)
    print("complete Recalc 5/5 DUMP frames, price 7 -> 11 -> 7, literal empty and error")
