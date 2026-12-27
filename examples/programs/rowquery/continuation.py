"""Independent windows and targeted failure controls."""
import csv
import shutil
from advanced import frames, invoke


def bounded(here, s, engine, command, emit, wire):
    sql = ("select id,sum(v) over w as acc from T window w as "
           "(partition by k order by id rows between 1 preceding and current row) "
           "order by id limit 1 offset 1")
    batch, expected = [], []
    for name, key in [("middle", 1), ("change", 2)]:
        s.dataset(name, T=("id:i64 k:i64 v:i64", [(0, 1, 2), (1, key, 3)]))
        with (s.root / name / "T.csv").open(newline="") as f:
            assert list(csv.reader(f)) == [["0", "1", "2"], ["1", str(key), "3"]]
        expected.append([tuple(map(wire, row)) for row in s.db[name].execute(sql)])
        batch.append(name+"\tscan\t"+sql)
    assert expected == [[("i1", "i5")], [("i1", "i3")]]
    scratch = s.root / "reset"
    scratch.mkdir()
    for src in here.glob("*.vva"):
        shutil.copy(src, scratch)
    path = scratch / "window.vva"
    code = path.read_text()
    mark = "// Never reset this tail at a run or page cut."
    assert code.count(mark) == 1
    path.write_text(code.replace(mark, "if self.number == plan.offset { self.frame.clear(); }"))
    for wrong, src in [(False, here), (True, scratch)]:
        program = emit(src / "spill.vva", s.root / ("reset.vvair" if wrong else "spill.vvair"))
        actual = frames(invoke(command, program, engine, s.root, batch))
        assert len(actual) == 2
        mismatches = []
        for i, (names, rows, meta) in enumerate(actual):
            assert names == ["id", "acc"] and meta["window_runs"] == "2"
            if rows != expected[i]:
                mismatches.append((i, rows, expected[i]))
        if wrong:
            assert mismatches == [(0, [("i1", "i3")], [("i1", "i5")])], mismatches
        else:
            assert not mismatches and [m["frame_peak"] for _, _, m in actual] == ["2", "1"]
            bad = batch[0].replace("1 preceding", "4097 preceding")
            assert invoke(command, program, engine, s.root, [bad]).startswith("!\tpreceding\t")
    print("complete 2/2 pages peak 2,1 and mutant 3 vs 5 with passing partition control")


def compact(here, s, engine, command, emit, wire):
    s.dataset("owners", T=("id:i64 a:text b:text", [
        (0, "same", "x"), (1, "same", "x"), (2, "same", "y"),
        (3, None, "x"), (4, "same", "x"), (5, None, "x"), (6, "x", "same")]))
    sql = ["select distinct a,b from T", "select distinct b,a from T order by b,a",
           "select a,count(distinct b) as n from T group by a order by a"]
    expected = [[tuple(map(wire, row)) for row in s.db["owners"].execute(q)] for q in sql]
    assert expected[0] == [("tsame", "tx"), ("tsame", "ty"), ("n", "tx"), ("tx", "tsame")]
    program = s.root / "compact.vvair"
    emit(here / "spill.vva", program)
    for size in (1, 128):
        actual = frames(invoke(command, program, engine, s.root, ["owners\tscan\t"+q for q in sql], size))
        assert [rows for _, rows, _ in actual] == expected
    print("complete 6/6 projected and grouped distinct keys with equal text across owners")
