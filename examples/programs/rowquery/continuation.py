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
        program = emit(src / "spill.vva", s.root / ("reset.vvair" if wrong else "bounded.vvair"))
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


def observe_tasks(binary, expected):
    import os
    import subprocess
    import time
    peak = 0
    # The executable has exactly one par call. Sample only this child,
    # never the compiler. Repeat to tolerate a missed short-lived worker.
    for attempt in range(8):
        with subprocess.Popen([binary], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            deadline = time.monotonic() + 15
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("parallel entry")
                    try:
                        peak = max(peak, len(os.listdir(f"/proc/{child.pid}/task")))
                    except FileNotFoundError:
                        break
                    if peak >= 2:
                        break
                out, error = child.communicate(timeout=15)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()
        assert child.returncode == 0 and out.decode() == expected, (error, out[:100])
        if peak >= 2:
            break
    print("native child peak tasks", peak, "attempts", attempt+1, flush=True)
    assert peak >= 2, "no second native task observed"


def parallel(here, s, engine, command, emit, wire):
    bad = s.root / "overlap"
    bad.mkdir()
    for src in here.glob("*.vva"):
        shutil.copy(src, bad)
    path = bad / "ranges.vva"
    code = path.read_text()
    assert code.count("ix, cut, right") == 1
    path.write_text(code.replace("ix, cut, right", "ix, cut, left"))
    refusal = command("check", path, reject=True)
    assert "ranges.vva:65:63: E_BORROW left.* conflicts with exclusive borrow" in refusal, refusal
    program = emit(here / "ranges.vva", s.root / "ranges.vvair")
    for name, size in [("cross", 81), ("overflows", 10), ("observe", 512)]:
        if name == "observe" and engine != "native":
            continue
        data = [(int(i >= size-3), i//3, None if i%7 == 0 else i%9-3) for i in range(size)]
        if name == "overflows":
            data = [(i//5, i, v) for i, v in enumerate([0, 2**63-1, 1, 0, 0, -2**63, -1, 0, 0, 0])]
        s.dataset(name, T=("k:i64 score:i64 v:i64", data))
        if name == "overflows":
            invalid = [i for i in range(size) if not -2**63 <= sum(v for k, _, v in data[:i+1]
                                                                  if k == data[i][0]) < 2**63]
            assert invalid == [2, 3, 4, 6, 7, 8, 9]
            expected = f"!overflow {invalid[0]}\n"
        else:
            sql = ("select rank() over (partition by k order by score),sum(v) over "
                   "(partition by k order by score,rowid rows between 63 preceding and current row) "
                   "from T order by rowid")
            expected = "".join(f"{rank} {total if total is not None else 'NULL'}\n"
                               for rank, total in s.db[name].execute(sql))
        for width in [1, 2]:
            grants = ["--grant", f"tables={s.root/name}", "--grant", "out", "--grant", f"threads={width}"]
            if name == "observe" and width == 2:
                binary = s.root / "workers"
                command("build", program, "--no-store", *grants, "-o", binary)
                observe_tasks(binary, expected)
            else:
                actual = command("run", program, "--engine", engine, *grants)
                assert actual == expected, (name, width, actual[:100])
    print("complete 2/2 widths, 81 ranks and sums, overflow ordinal 2, overlap refused")


def sealed(here, s, engine, command, emit, wire):
    from advanced import publish
    catalog = s.root / "seal"
    catalog.mkdir()
    s.dataset("frozen", T=("id:i64", [(3,), (1,), (2,)]))
    for name in ("first", "replacement"):
        shutil.copytree(s.root / "frozen", catalog / name)
    publish(catalog, "first")
    line = "@seal\tpage-scan\tselect id from T order by id limit 1"
    [(_, rows, meta)] = memory(s, engine, command, [line])
    assert rows == [("i1",)] and meta["next"].startswith("+1:")
    resume = line+"\t"+meta["next"]
    assert memory(s, engine, command, [resume])[0][1] == [("i2",)]
    publish(catalog, "replacement")
    result = command("run", s.root / "main.vvair", "--engine", engine, "--grant", f"tables={s.root}",
                     "--grant", "input", "--grant", "out", "--grant", "threads=1", stdin=resume+"\n")
    assert result == "!\tstale\t0\n"
    for name, mistake in [("overwrite", "page.after = Some(0usize);"),
                          ("forge", 'let page = crate::cursor::Page { binding: String::new(), after: None };')]:
        scratch = s.root / name
        scratch.mkdir()
        for src in here.glob("*.vva"):
            shutil.copy(src, scratch)
        path = scratch / "session.vva"
        code = path.read_text().replace("let page = crate::cursor", "let mut page = crate::cursor")
        site = "        resume = page.position();"
        assert code.count(site) == 1
        path.write_text(code.replace(site, "        "+mistake+"\n"+site))
        diagnostic = command("check", scratch / "main.vva", reject=True)
        print(name, diagnostic.splitlines()[0], flush=True)
        column = 9 if name == "overwrite" else 20
        assert f"session.vva:48:{column}: E_SEAL" in diagnostic and "declared member of cursor::Page" in diagnostic, diagnostic
    print("complete 2/2 seal refusals, valid resume and retired snapshot")


def contracts(here, s, engine, command, emit, wire):
    work = s.root / "contracts"
    work.mkdir()
    span = work / "span.vva"
    shutil.copy(here / "span.vva", span)
    static = work / "static.vva"
    static.write_text("mod span;\npub fn main() -> usize { span::count(2, 3) }\n")
    assert command("run", static, "--engine", engine) == "1\n"
    static.write_text(static.read_text().replace("2, 3", "3, 2"))
    msg = command("check", static, reject=True)
    assert "static.vva:2:26: E_CONTRACT cannot prove precondition of `span::count`: arg0 <= arg1" in msg
    assert "span.vva:1:1)" in msg
    dynamic = work / "dynamic.vva"
    dynamic.write_text("""mod span;
pub fn main(mut args: Arguments) -> usize {
    let words = args.args();
    if words.len() != 1 { return 0; }
    let n = words[0].len();
    span::count(2, n)
}
""")
    def run(word, reject=False):
        return command("run", dynamic, "--engine", engine, "--grant", "args", "--", word, reject=reject)
    assert run("aa") == "0\n" and run("aaa") == "1\n"
    pre = run("a", True)
    print("pre", pre, flush=True)
    assert "span.vva:1: R0009 precondition failed" in pre, pre
    span.write_text(span.read_text().replace("{ end - start }", "{ end - start + 1 }"))
    post = run("aaa", True)
    print("post", post, flush=True)
    assert "span.vva:2: R0010 postcondition failed" in post, post
    print("complete 1/1 static refusal, 2/2 dynamic traps, positive and empty spans")
    program = emit(here / "ranges.vva", s.root / "spans.vvair")
    for name, data, expected in [("spanok", [(0, 0, 2), (0, 1, 3)], "1 2\n2 5\n"),
                                 ("unordered", [(0, 1, 2), (0, 0, 3)], "!order\n")]:
        s.dataset(name, T=("k:i64 score:i64 v:i64", data))
        result = command("run", program, "--engine", engine, "--grant", f"tables={s.root/name}",
                         "--grant", "out", "--grant", "threads=1")
        assert result == expected


def ties(here, s, engine, command, emit, wire):
    from advanced import publish
    catalog = s.root / "three"
    catalog.mkdir()
    data = [(i, 1, 0 if i == 0 else 9 if i in (10, 21, 32) else 3,
             None if i % 4 == 0 else i-5) for i in range(33)]
    s.dataset("triple", T=("id:i64 k:i64 score:i64 v:i64", data))
    shutil.copytree(s.root / "triple", catalog / "tie")
    publish(catalog, "tie")
    sql = ("select id,score,rank() over w as place,sum(v) over w as total from T "
           "window w as (partition by k order by score rows between 2 preceding and current row) "
           "qualify rank() over w <= 2 order by score limit 9")
    oracle = ("select * from (select id,score,rank() over (partition by k order by score) as place,"
              "sum(v) over (partition by k order by score,id rows between 2 preceding and current row) "
              "from T) where place<=2 order by score,id")
    expected = [tuple(map(wire, row)) for row in s.db["triple"].execute(oracle)]
    assert len(expected) == 30 and all(row[2] == "i2" for row in expected[1:])
    program = emit(here / "spill.vva", s.root / "triple.vvair")
    query = "@three\tpage-scan\t"+sql
    request = query
    for start in range(0, len(expected), 9):
        [(cols, rows, meta)] = frames(invoke(command, program, engine, s.root, [request], 11))
        assert cols == ["id", "score", "place", "total"] and rows == expected[start:start+9], rows
        assert meta["window_runs"] == meta["runs"] == "3" and meta["frame_peak"] == "3"
        if start+9 < len(expected):
            # The cursor ordinal is in the qualified relation in input order.
            token = f"+{start+8}:9:three/tie4:scan0:{len(sql)}:{sql}"
            assert meta["next"] == token, meta
            request = query+"\t"+token
        else:
            assert "next" not in meta
    print("complete 30/30 top rows, 29 tied over three runs, four pages and three exact cursors")


def retirement(here, s, engine, command, emit, wire):
    import os
    import signal
    import race
    import recovery
    from advanced import publish
    catalog = s.root / "rotated"
    catalog.mkdir()
    store = s.root / "rotate-store"
    store.mkdir()
    for gen, base in [("old", 1), ("new", 11)]:
        s.dataset("rotate"+gen, T=("n:i64", [(base+i,) for i in (3, 0, 1, 2)]))
        shutil.copytree(s.root / ("rotate"+gen), catalog / gen)
    program = emit(here / "material.vva", s.root / "rotate.vvair")
    line = "@rotated\tscan\tselect n from T order by n"
    children = []

    def launch(action, gen):
        return race.launch(children, program, engine, *recovery.grants(s.root, store),
                           action, "2", "rotated/"+gen, line)

    def read(child, release=None):
        out, err = child.communicate(release, timeout=90)
        assert child.returncode == 0, err
        return out.decode()

    def page(data, first, offset):
        [(cols, rows, meta)] = frames(data)
        assert cols == ["n"] and rows == [(wire(first),), (wire(first+1),)], rows
        assert meta == dict(emitted="2", total="4", offset=str(offset))

    try:
        publish(catalog, "old")
        assert read(launch("build", "old")) == "stored\n"
        page(read(launch("next-0", "old")), 1, 2)
        held = launch("hold", "old")
        race.ready(held, b"held\n")
        publish(catalog, "new")
        shutil.rmtree(catalog / "old")
        assert read(launch("build", "new")) == "stored\n"
        assert not (store / "run0").exists() and (store / "run1").is_file()
        page(read(launch("next-0", "new")), 11, 2)
        assert read(launch("next-2", "old")) == "!\tstale\t0\n"
        page(read(held, b"+"), 3, 2)
        page(read(launch("next-2", "new")), 13, 4)
    finally:
        for child in children:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
    print("complete 4/4 old and new pages, old binding stale at the same offset")


def counting(here, s, engine, command, emit, wire):
    s.dataset("tally", T=("id:i64 k:i64 v:text", [
        (0, None, None), (1, None, ""), (2, None, None), (3, None, None),
        (4, 1, "x"), (5, 1, "x"), (6, 1, None)]))
    sql = ("select id,count(*) over w as n,count(v) over w as present from T "
           "window w as (partition by k order by id rows between {} preceding and current row) "
           "order by id")
    queries = [sql.format(n) for n in [0, 1, "unbounded"]]
    expected = [[tuple(map(wire, r)) for r in s.db["tally"].execute(q)] for q in queries]
    batch = ["tally\tscan\t"+q for q in queries]
    program = emit(here / "spill.vva", s.root / "tally.vvair")
    for size in [1, 8]:
        actual = frames(invoke(command, program, engine, s.root, batch, size))
        assert [rows for _, rows, _ in actual] == expected, actual
        assert [m["frame_peak"] for _, _, m in actual[:2]] == ["1", "2"]
    demo = (here / "bounded.tsv").read_text().splitlines()
    [(names, rows, meta)] = frames(invoke(command, program, engine, here / "fixtures", demo, 2))
    assert names == ["project", "seconds", "n", "elapsed"] and meta["frame_peak"] == "2"
    assert rows == [tuple(map(wire, row)) for row in
                    [(1, 5, 1, 5), (1, 6, 2, 11), (1, 12, 2, 18), (2, 8, 1, 8)]]
    print("complete 6/6 count windows, zero preceding, NULL eviction and bounded demo")
