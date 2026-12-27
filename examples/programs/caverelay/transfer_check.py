from pathlib import Path
from tempfile import TemporaryDirectory

from history_check import RUNS, saved
from season_check import FIX, SOURCE, compare, decode, levels, trace


def transfers(target, run):
    guest = (FIX / "guest.pack").read_text()
    catalog = levels(guest)
    records = []
    for i, (key, x, y) in enumerate([(91, "20000", "52226"), (78, "5226", "0000"),
                                     (64, "5226", "0000")], 1):
        board, rows = trace(catalog[key][2], decode(x, y))
        assert board.status == 1
        records.append(f"record {i} {key} {x} {y} {board.record()} {rows[-1]}")
    foreign = "\n".join([f"season1 {len(guest)}", guest, *records, "open 91 64 78", ""])
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        (root / "guest.pack").write_text(guest)
        source, dest = root / "guest.campaign", root / "campaign"
        source.write_text(foreign)
        compare(run(root, ["begin"]), ["open 11"])
        empty = dest.read_bytes()
        compare(run(root, ["import 0 1 22", "import 0 2 11 3 11", "import 0 2 11 2 11"]),
                ["E record 2 locked", "E import 5 mission", "E import 4 duplicate"])
        assert dest.read_bytes() == empty
        source.write_text(foreign.replace("open 91", "open 92"))
        compare(run(root, ["import 0 2 11"]), ["E campaign 0 mismatch"])
        assert dest.read_bytes() == empty
        source.write_text(foreign)
        compare(run(root, ["import 0 2 11 1 22", "import 0 2 11"]),
                ["import 2 1 1 2", "E import 1 stale"])
        text, audit, _ = saved([RUNS[0], RUNS[3]])
        compare(run(root, ["audit"]), audit)
        assert dest.read_text() == text and source.read_text() == foreign
        print("partial import remapped 2 of 3 attempts, 5 refusals and fresh replay")


def rebuild(here, target, compiler, emit, engine, timeout, invoke):
    from contextlib import closing
    import sqlite3
    from journal_check import session
    from sync_check import fixture, resolve, REOPEN

    with TemporaryDirectory(dir=target) as tmp, closing(sqlite3.connect(":memory:")) as db:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        compare(invoke(root, ["begin"]), ["open 11"])
        db.execute("CREATE TABLE runs(id, loads, turns, energy)")
        campaigns = []
        clean = emit(here, "duo.vva")
        faulty = fixture(here, root, emit)
        for slot, fault in enumerate(["file", "directory"], 1):
            key, a, b = RUNS[slot-1]
            initial = levels()[key][2]
            before = trace(initial, decode(a[:-1], b[:-1]))[0]
            after, rows = trace(initial, decode(a, b))
            assert after.status == 1
            db.execute("insert into runs values(?,?,?,?)",
                       (slot, after.delivered, after.time, after.energy()))
            pending = f"1 1 {a[:-1]} {b[:-1]} {before.record()} 4"
            done = f"1 0 {a} {b} {after.record()} 5"
            head = f"turn1 11 {len(SOURCE)}\n{SOURCE}\npending "
            old = head + "6 12 0 " + pending + "\n"
            new = head + "12 12 0 " + done + "\n"
            links = root / fault
            links.mkdir()
            (links / "pack").write_text(SOURCE)
            turn = links / "turn"
            turn.write_text(old)
            request = f"resolve 1 4 {a} {b}"
            (links / fault).touch()
            reason = "sync 0" if fault == "file" else "uncertain 1"
            got = resolve(links, compiler, faulty, engine, timeout, pending, request)
            assert got == ([], f"E resolve 0 save {reason} 1 4\n"), got
            (links / fault).unlink()
            assert turn.read_text() == (old if slot == 1 else new)
            start = pending if slot == 1 else done
            got = session(links, compiler, clean, engine, timeout,
                          [REOPEN, (1, request), (0, "confirm"), (0, "submit 1")])
            compare(got, [start, "resolved " + done, rows[-1], f"record 1 11 {a} {b}", "closed"])
            assert turn.read_text() == new
            source = root / f"source{slot}"
            source.mkdir()
            (source / "pack").write_text(SOURCE)
            content = saved([(key, a, b)])[0]
            compare(invoke(source, ["begin", got[-2]]), ["open 11", *content.splitlines()[-2:]])
            campaigns.append((source / "campaign").read_text())
            assert campaigns[-1] == content
            (root / "guest.campaign").write_text(content)
            compare(invoke(root, [f"rebuild {slot} 1 {slot}"]), [f"rebuilt {slot}"])
        sql = ("select rank() over(order by loads desc, turns, energy desc), * "
               "from runs order by 1,id")
        ranks = db.execute(sql).fetchall()
        assert [r[0] for r in ranks] == [1, 1] and campaigns[0] != campaigns[1]
        expected = ["league 2"] + [f"rank {i} {j} 11 1 Q {d} {t} {e}" for i,j,d,t,e in ranks]
        compare(invoke(root, ["league"]), expected)
        league = root / "campaign"
        identity = league.stat().st_ino
        for slot in (2, 1):
            (root / "guest.campaign").write_text(campaigns[slot-1])
            compare(invoke(root, [f"rebuild {slot} 1 {slot}", f"rebuild {3-slot} 1 {slot}", "league"]),
                    [f"duplicate {slot}", "E rebuild 1 conflict", *expected])
            assert league.stat().st_ino == identity and league.read_text() == image(RUNS[:2], [(1, 1), (2, 1)])
        print("two sync recoveries, two campaigns, SQLite ranks 1 1 before and after both duplicates")


def image(runs, keys):
    lines = saved(runs)[0].splitlines()
    for i, (campaign, attempt) in enumerate(keys, -len(runs)-1):
        lines[i] += f" source {campaign} {attempt}"
    return "\n".join(lines) + "\n"


class League:
    def __init__(self):
        self.keys = {}
        self.wins = []

    def admit(self, slot, campaign, attempt, win):
        key = campaign, attempt
        old = self.keys.get(key)
        if slot <= len(self.wins) and slot != old:
            return "E rebuild 1 conflict"
        if old:
            if self.wins[old-1] != win:
                return "E rebuild 1 conflict"
            return f"duplicate {old}"
        assert slot == len(self.wins) + 1
        self.keys[key] = slot
        self.wins.append(win)
        return f"rebuilt {slot}"

    def check(self, root, run):
        assert (root / "campaign").read_text() == image(self.wins, self.keys)
        boards = saved(self.wins)[2]
        scores = [(-b.delivered, b.time, -b.energy()) for b in boards]
        rows = [f"league {len(scores)}"]
        for slot in sorted(range(len(scores)), key=scores.__getitem__):
            rank = sorted(scores).index(scores[slot]) + 1
            loads, ticks, energy = scores[slot]
            rows.append(f"rank {rank} {slot+1} {self.wins[slot][0]} 1 Q {-loads} {ticks} {-energy}")
        compare(run(root, ["league"]), rows)


def origins(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as temp:
        root = Path(temp)
        (root / "pack").write_text(SOURCE)
        (root / "guest.campaign").write_text(saved(RUNS[:3])[0])
        compare(invoke(root, ["begin", "rebuild 1 1 0", "rebuild 1 3 9"]),
                ["open 11", "E rebuild 3 campaign", "E rebuild 2 unfinished"])
        model = League()
        for slot, campaign, attempt in [(1, 8, 1), (1, 9, 1), (2, 9, 1), (3, 8, 2), (3, 8, 2)]:
            answer = model.admit(slot, campaign, attempt, RUNS[attempt-1])
            compare(invoke(root, [f"rebuild {slot} {attempt} {campaign}"]), [answer])
            model.check(root, invoke)
        path = root / "campaign"
        text = path.read_text()
        for suffix in ("source 8 1", "source 9 0", "source 0 1"):
            path.write_text(text.replace("source 9 1", suffix))
            compare(invoke(root, ["league"]), ["E campaign 0 source"])
        print("three tied slots, distinct and identical tracks, three malformed bindings refused")


def lost_reply(here, target, compiler, emit, engine, timeout, invoke):
    from publication_check import interrupted, probes, season_args
    from subprocess import run

    for mutant in (False, True):
        with TemporaryDirectory(dir=target) as temp:
            root = Path(temp)
            probes(here, root)
            if mutant:
                path = root / "transfer.vva"
                old = "if prior.origin == Some(key)"
                assert path.read_text().count(old) == 1
                path.write_text(path.read_text().replace(old, "if prior.id == slot"))
            args = season_args(root, compiler, emit(root, "season.vva"), engine)

            def call(folder, commands):
                assert folder == root
                return run(args, input="\n".join(commands) + "\n", check=True, timeout=timeout,
                           capture_output=True, text=True).stdout.splitlines()

            (root / "pack").write_text(SOURCE)
            guest = root / "guest.campaign"
            guest.write_text(saved(RUNS[:1])[0])
            compare(call(root, ["begin"]), ["open 11"])
            cut = root / "cut6"
            cut.touch()
            with interrupted(root, args, "rebuild 1 1 7\n", timeout):
                assert (root / "campaign").read_text() == image(RUNS[:1], [(7, 1)])
            cut.unlink()
            model = League()
            model.admit(1, 7, 1, RUNS[0])
            model.check(root, call)
            # Same slot is the nearby control for both implementations.
            for slot in (1, 2):
                want = model.admit(slot, 7, 1, RUNS[0])
                got = call(root, [f"rebuild {slot} 1 7"])
                try:
                    compare(got, [want])
                except AssertionError as error:
                    assert mutant and slot == 2 and error.args == ((0, "rebuilt 2", "duplicate 1"),)
                    assert (root / "campaign").read_text() == image([RUNS[0]] * 2, [(7, 1)] * 2)
                    compare(call(root, ["league"]), ["E campaign 0 source"])
                    print("slot-only retry wrote two awards, expected duplicate 1, got rebuilt 2")
                    break
                model.check(root, call)
            else:
                assert not mutant, "slot-only mutant survived"
                guest.write_text(saved([RUNS[1]])[0])
                for campaign in (7, 8):
                    want = model.admit(2, campaign, 1, RUNS[1])
                    compare(call(root, [f"rebuild 2 1 {campaign}"]), [want])
                    model.check(root, call)
                print("killed after rename, duplicate 1, changed track refused, two distinct ties")
