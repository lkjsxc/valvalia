"""Check the unchanged peer's three worksheet states with a fresh database per revision."""
import csv
import shutil
import sqlite3
from advanced import invoke, publish


def oracle(directory, price):
    with (directory / "Stock.dump").open(newline="") as source:
        records = list(csv.reader(source))
    assert len(records) == 16
    cells = {a: None if tag == "B" else int(text) if tag == "N" else text for a, tag, text in records}
    assert cells["C2"] == price and cells["D2"] == 2*price and cells["D4"] == 2*price+12
    db = sqlite3.connect(":memory:")
    db.executescript("""
      create table Stock(item text collate binary, qty integer, price integer, cost integer);
      create table Vendors(item text collate binary, id integer);
      create table Versions(vendor integer, version text collate binary);
    """)
    db.executemany("insert into Stock values(?,?,?,?)",
                   [[cells[col + str(i)] for col in "ABCD"] for i in (2, 3, 4)])
    for name in ("Vendors", "Versions"):
        with (directory / f"{name}.csv").open(newline="") as source:
            db.executemany(f"insert into {name} values(?,?)", csv.reader(source))
    return db


def compare(s, engine, command, check_frame, wire):
    join = (" from Stock s left join Vendors v on v.item=s.item "
            "left join Versions r on r.vendor=v.id ")
    group = ("select s.item,s.cost,count(distinct r.version) as copies" + join +
             "group by s.item,s.cost order by s.cost desc,s.item")
    window = ("select s.item,r.version,s.cost,row_number() over w as rn,sum(s.cost) over w as spent" +
              join + "window w as (partition by v.id order by r.version,s.item "
              "rows between unbounded preceding and current row) order by v.id,rn")
    mode = "split-hash+hash"
    batch = []
    for i, price in enumerate([7, 11, 7]):
        name = "revision" + str(i)
        catalog = s.root / name
        catalog.mkdir()
        directory = catalog / "stock"
        shutil.copytree(s.root / f"book{i}", directory)
        schema = directory / "schema"
        schema.write_text(schema.read_text().replace("@dump ", "@audit "))
        publish(catalog, "stock")
        s.db[name] = oracle(directory, price)
        for key, sql in [("by_cost", group), ("running", window), ("slice", window + " limit 2 offset 1")]:
            s.query(name, sql, mode, True)
            case = s.cases.pop()
            text = ":" + key + ("" if i else " " + sql)
            case.line = f"@{name}\t{mode}\t{text}"
            case.meta = dict(statement=key, generation=name + "/stock", reuse=str(int(i != 0)))
            batch.append(case)
        assert batch[-1].rows == batch[-2].rows[1:3]
        s.db[name].close()
    for k in range(3):
        assert batch[k].rows == batch[k+6].rows != batch[k+3].rows
    raw = invoke(command, s.root / "spill.vvair", engine, s.root, [c.line for c in batch], 2, 2)
    lines = iter(raw.splitlines())
    for case in batch:
        check_frame(case, lines)
    assert next(lines, None) is None
    broken = s.root / "badmath"
    shutil.copytree(s.root / "revision0/stock", broken)
    dump = broken / "Stock.dump"
    text = dump.read_text()
    for cell, failure in [("D2,N,14", 7), ("D4,N,26", 15)]:
        assert cell in text
        dump.write_text(text.replace(cell, cell[:-1]+"0"))
        assert invoke(command, s.root / "spill.vvair", engine, s.root,
                      ["badmath\tscan\tselect item from Stock"]) == f"!\taudit\t{failure}\n"
    print("complete 9/9 Recalc audit queries, 3 fresh SQLite oracles, two incorrect costs refused")
