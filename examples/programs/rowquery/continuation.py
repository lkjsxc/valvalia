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
    path.write_text(code.replace(mark, "if self.number == plan.offset { self.frame.items.clear(); }"))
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


def common(here, s, engine, command, emit, wire):
    import subprocess
    pin = "15a15e41f2829a5024db428431e69d962dea0696"
    root = s.root / "shared"
    root.mkdir()
    archive = subprocess.check_output(["git", "archive", pin, "examples/programs/recalc",
                                       "LICENSE", "NOTICE"], timeout=30)
    subprocess.run(["tar", "-xf", "-", "-C", root], input=archive, check=True, timeout=30)
    peer = root / "examples/programs/recalc"
    for name in ("frame.vva", "contributions.vva"):
        assert not (peer / name).exists()
        shutil.copy(here / name, peer)
    assert (peer / "frame.vva").read_bytes() == (here / "frame.vva").read_bytes()
    data = [(0, 0, 2), (1, 0, 3), (2, 0, -6), (3, 1, 5), (4, 1, 7), (5, 1, 11)]
    with (peer / "contributions.csv").open("w", newline="") as f:
        csv.writer(f).writerows([(("" if k == 0 else "PLAN!") + f"D{i+1}", "N", v) for i, k, v in data])
    totals = [sum(x for _, group, x in data[max(0, i-1):i+1] if group == k) for i, k, v in data]
    assert totals == [2, 5, -3, 5, 12, 18]
    actual = command("run", peer / "contributions.vva", "--engine", engine, "--grant", "out")
    assert actual == "".join(f"{v}\n" for v in totals), actual
    s.dataset("costs", T=("id:i64 k:i64 v:i64", data))
    sql = ("select id,sum(v) over w as total from T window w as "
           "(partition by k order by id rows between 1 preceding and current row) order by id")
    expected = [tuple(map(wire, row)) for row in s.db["costs"].execute(sql)]
    assert expected == [(wire(i), wire(n)) for i, n in enumerate(totals)]
    result = memory(s, engine, command, ["costs\tscan\t"+sql])
    [(names, rows, meta)] = result
    assert rows == expected and meta["frame_peak"] == "2"
    print("complete 6/6 SQL and 6/6 Recalc contributions, identical frame bytes")


def memory(s, engine, command, batch):
    return frames(command("run", s.root / "main.vvair", "--engine", engine, "--grant", f"tables={s.root}",
                          "--grant", "input", "--grant", "out", "--grant", "threads=1",
                          stdin="".join(line+"\n" for line in batch)))


def captured(here, s, engine, command, emit, wire):
    data = [(0, None, 1, 2), (1, None, 2, 3), (2, 1, 2, 7), (3, 1, 1, None)]
    s.dataset("alternate", T=("id:i64 a:i64 b:i64 v:i64", data))
    batch, expected = [], []
    for i, col in enumerate("abab"):
        sql = (f"select id,sum(v) over w as total from T window w as (partition by {col} "
               "order by id rows between 1 preceding and current row) order by id")
        batch.append(f"alternate\tscan\t:{col}" + (" "+sql if i < 2 else ""))
        expected.append([tuple(map(wire, row)) for row in s.db["alternate"].execute(sql)])
    assert expected[0] != expected[1] and expected[0][1][-1] == "i5"
    for i, (_, rows, meta) in enumerate(memory(s, engine, command, batch)):
        assert rows == expected[i] and meta["statement"] == "abab"[i] and meta["reuse"] == str(int(i >= 2))
    assert i == 3
    print("complete 4/4 alternating partition predicates with NULL peers")


def lazy(here, s, engine, command, emit, wire):
    import heapq
    data = [(0, 3), (1, 1), (2, 3), (3, 5)]
    s.dataset("held", T=("id:i64 score:i64", data))
    runs = [sorted((k, i) for i, k in data[n:n+2]) for n in (0, 2)]
    trace = list(heapq.merge(*runs))
    assert trace == [(1, 1), (3, 0), (3, 2), (5, 3)]
    program = emit(here / "spill.vva", s.root / "held.vvair")
    batch = [f"held\tscan\tselect id,score from T order by score limit 2 offset {cut}" for cut in (0, 2, 4)]
    result = frames(invoke(command, program, engine, s.root, batch, 2))
    for cut, (cols, rows, meta) in zip((0, 2, 4), result, strict=True):
        assert cols == ["id", "score"] and meta["runs"] == "2"
        assert rows == [(wire(i), wire(k)) for k, i in trace[cut:cut+2]]
    print("complete 3/3 lazy pages, equal heads 0 then 2, exhausted tail")


def late(here, s, engine, command, emit, wire):
    from advanced import publish
    catalog = s.root / "damage"
    catalog.mkdir()
    s.dataset("healthy", T=("id:i64", [(i,) for i in range(6)]))
    for label in ("clean", "bad"):
        shutil.copytree(s.root / "healthy", catalog / label)
    (catalog / "bad/T.csv").write_bytes(b"0\n1\n2\n3\n4\nx\n")
    line = "@damage\tpage-scan\tselect id from T order by id limit 1"
    program = emit(here / "spill.vva", s.root / "correct.vvair")
    publish(catalog, "bad")
    assert invoke(command, program, engine, s.root, [line], 3) == "!\tinteger\t10\trun=0\tordinal=5\n"
    publish(catalog, "clean")
    [(_, rows, meta)] = frames(invoke(command, program, engine, s.root, [line], 3))
    assert rows == [("i0",)] and meta["next"].startswith("+0:")
    scratch = s.root / "damaged"
    scratch.mkdir()
    for src in here.glob("*.vva"):
        shutil.copy(src, scratch)
    path = scratch / "runs.vva"
    code = path.read_text()
    mark = "if file.write_all(&bytes)"
    assert code.count(mark) == 1
    path.write_text(code.replace(mark, "if first == 3 { bytes[4] = 255; }\n    "+mark))
    broken = emit(scratch / "spill.vva", s.root / "damaged.vvair")
    result = invoke(command, broken, engine, s.root, [line], 3)
    assert result == "!\tordinal\t10\trun=3\tordinal=2\n", result
    print("complete 2/2 late errors without cursors plus clean first page")
