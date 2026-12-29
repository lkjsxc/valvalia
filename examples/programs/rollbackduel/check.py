"""Independent full-history oracle and driver for Rollback Duel."""
import argparse
import itertools
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
ACTIONS = ["idle", "left", "right", "hit", "guard"]


def advance(pos, actions):
    tentative = tuple(max(0, min(6, p + (a == "right") - (a == "left")))
                      for p, a in zip(pos, actions))
    return tentative if tentative[0] < tentative[1] else pos


def arena():
    for pos in itertools.combinations(range(7), 2):
        for moves in itertools.product(ACTIONS, repeat=2):
            yield "%d %d\n" % advance(pos, moves)


def run(cmd, data="", timeout=300):
    p = subprocess.run(cmd, cwd=ROOT, input=data, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode or p.stderr:
        raise SystemExit(f"{cmd} exited {p.returncode}\n{p.stderr[:2000]}\n{p.stdout[:300]}")
    return p.stdout


def compare(label, got, expected):
    if got != expected:
        for i, (x, y) in enumerate(itertools.zip_longest(
                got.splitlines(True), expected.splitlines(True)), 1):
            if x != y:
                raise SystemExit(f"{label} line {i}\nexpected {y!r}\nreceived {x!r}")
        raise SystemExit(label)


def simulate(state, moves):
    a, b, x, y = state
    a, b = advance((a, b), moves)
    events = "".join(name for i, name in enumerate("AB")
                     if a + 1 == b and moves[i] == "hit" and moves[1-i] != "guard")
    return (a, b, x + ("A" in events), y + ("B" in events)), events or "-"


def render(state, points):
    return " ".join(map(str, (*state, points)))


def exact(data, offset=0):
    tick, state = 0, (2, 3, 0, 0)
    for line_no, line in enumerate(data.splitlines(), offset+1):
        w = line.split()
        def error(field, reason):
            return f"error {line_no} {field} {reason}\n"
        if len(line.encode()) > 512:
            yield error(1, "line-limit")
        elif not w:
            yield error(1, "missing")
        elif w == ["exact"]:
            tick, state = 0, (2, 3, 0, 0)
        elif w[0] != "play":
            yield error(1, "command")
        elif len(w) != 3:
            yield error(min(4, len(w)+1), "extra" if len(w)>3 else "missing")
        elif any(a not in ACTIONS for a in w[1:]):
            yield error(2 if w[1] not in ACTIONS else 3, "action")
        elif tick >= 256:
            yield error(1, "tick-limit")
        else:
            tick += 1
            state, events = simulate(state, w[1:])
            yield f"tick {tick} {render(state, events)}\n"


def project(plays, known, side):
    """Find the greatest known tick independently for each guess."""
    result = {}
    state = (2, 3, 0, 0)
    for t, pair in enumerate(plays, 1):
        remote = 1-side
        k = max((j for who, j in known if who == remote and j <= t), default=0)
        moves = list(pair)
        moves[remote] = plays[k-1][remote] if k else "idle"
        state, events = simulate(state, moves)
        result[t] = (moves, k == t, state, events)
    return result


def view(side, window, through):
    for t, (moves, known, state, events) in window.items():
        if t <= through:
            continue
        codes = "".join(("+" if i == side or known else "?") + a[0]
                        for i, a in enumerate(moves))
        yield f"{'AB'[side]} {t} {codes} {render(state, events)}\n"


class Notices:
    def __init__(self):
        self.pending = {}
        self.issued = self.cancelled = self.published = 0

    def event(self, kind, key):
        t, side = key
        return f"{kind} {self.pending[key]} {t} {side}\n"

    def report(self):
        n = len(self.pending)
        assert self.issued == n + self.cancelled + self.published
        return f"tickets {self.issued} {n} {self.cancelled} {self.published}\n"

    def drop(self, keys):
        for key in keys:
            yield self.event("cancel", key)
            del self.pending[key]
            self.cancelled += 1

    def reconcile(self, predicted):
        yield from self.drop(sorted(self.pending.keys() - predicted))
        for key in sorted(predicted - self.pending.keys()):
            self.issued += 1
            self.pending[key] = self.issued
            yield self.event("issue", key)

    def settle(self, through):
        for key in sorted(self.pending):
            if key[0] <= through:
                yield self.event("settled", key)
                del self.pending[key]
                self.published += 1
            else:
                yield self.event("pending", key)
        yield self.report()

    def close(self):
        yield from self.drop(sorted(self.pending, reverse=True))
        yield self.report()


def exhaustive():
    facts = ["deliver " + who + " " + tick + "\n"
             for who in "AB" for tick in "12"]
    for a, b, c, d in itertools.product(["guard", "hit"], repeat=4):
        for order in itertools.permutations(facts):
            yield f"saved 2\nplay {a} {b}\nplay {c} {d}\n" + "".join(order) + "finish\n"


def delayed(data, offset):
    notices = None

    def close(finished=False):
        yield from notices.close()
        state = (2, 3, 0, 0)
        for moves in plays[:through]:
            state, _ = simulate(state, moves)
        assert state[2] + state[3] == notices.published
        yield f"{'finished' if finished else 'aborted'} {through} {state[2]} {state[3]}\n"

    for line_no, line in enumerate(data.splitlines(), offset+1):
        op, *args = line.split()
        if op in ("history", "saved"):
            limit = int(args[0]) if args else 256
            if not 1 <= limit <= 256:
                yield f"error {line_no} 2 width\n"
                continue
            if notices:
                yield from close()
            notices = Notices()
            version = 0
            width = limit
            plays, known, through = [], set(), 0
            continue
        if notices is None:
            yield f"error {line_no} 1 closed\n"
            continue
        if op in ("finish", "abort"):
            if op == "finish" and through != len(plays):
                for tick in range(1, len(plays)+1):
                    for i, who in enumerate("AB"):
                        if (i, tick) not in known:
                            yield f"missing {who} {tick}\n"
                yield "open\n"
            else:
                yield from close(op == "finish")
                notices = None
            continue
        split = op in ("old-first", "new-first")
        cut = int(args.pop(0)) if split else 0
        if split and not 0 < cut < len(args)//2:
            yield f"error {line_no} 2 split\n"
            continue
        groups = [[]]
        if op == "play":
            if len(plays) - through >= width:
                yield f"error {line_no} 1 window\n"
                continue
            plays.append(args)
        else:
            if len(args) % 2 or not args:
                yield f"error {line_no} {len(args)+2} missing\n"
                continue
            facts = []
            error = None
            for i in range(0, len(args), 2):
                who, t = args[i:i+2]
                if who not in ("A", "B"):
                    error = f"{i+2+split} player"
                    break
                if not t.isdecimal() or not 1 <= int(t) <= len(plays):
                    error = f"{i+3+split} tick"
                    break
                facts.append(("AB".index(who), int(t)))
            if error:
                yield f"error {line_no} {error}\n"
                continue
            groups = [facts[:cut], facts[cut:]] if split else [facts]
        responses = []
        for facts in groups:
            before = [project(plays, known, side) for side in range(2)]
            known.update(facts)
            version += 1
            now = [project(plays, known, side) for side in range(2)]
            responses.append((version, before, now))
        if op == "new-first":
            responses.reverse()
        for number, before, now in responses:
            status = "accepted" if number == version else "stale"
            yield f"reply {number} {status}\n"
            for side in range(2):
                changed = [t for t in before[side] if before[side][t][0] != now[side][t][0]]
                if changed:
                    yield f"replay {'AB'[side]} {min(changed)} {len(plays)}\n"
            if number != version:
                yield "held\n"
                for side in range(2):
                    yield from view(side, now[side], through)
        yield f"view {len(plays)}\n"
        for side in range(2):
            yield from view(side, project(plays, known, side), through)
        predicted = {(t, p) for t, (_, _, _, events) in project(plays, known, 0).items()
                     if t > through for p in events.strip("-")}
        yield from notices.reconcile(predicted)
        state = (2, 3, 0, 0)
        for t, moves in enumerate(plays, 1):
            if not {(0, t), (1, t)} <= known:
                break
            state, events = simulate(state, moves)
            if t > through:
                for player in events.strip("-"):
                    yield f"point {t} {player}\n"
                through = t
        yield f"official {through} {state[2]} {state[3]}\n"
        yield from notices.settle(through)
    if notices:
        yield from close()


def fixture(name):
    return (HERE / "fixtures" / (name + ".txt")).read_text()


def mutation(cmd, work):
    data = fixture("prediction")
    expected = "".join(delayed(data, 0))
    compare("correct forecast", run(cmd, data), expected)
    for source in HERE.glob("*.vva"):
        shutil.copyfile(source, work / source.name)
    file = work / "client.vva"
    original = file.read_text()
    def change(anchor, value):
        nonlocal original
        assert original.count(anchor) == 1, anchor
        original = original.replace(anchor, value)
    change("    window: crate::window::Window,", "    arrival: Action,\n    window: crate::window::Window,")
    change("        window: crate::window::new(limit),", "        arrival: Action::Idle,\n        window: crate::window::new(limit),")
    change("self.history[i].remote = Some(fact.action);",
           "self.arrival = fact.action; self.history[i].remote = Some(fact.action);")
    change("for offset in first..self.window.len() {",
           "if appending { last = self.arrival; } for offset in first..self.window.len() {")
    file.write_text(original)
    wrong_cmd = [work / "main.vva" if arg == HERE / "main.vva" else arg for arg in cmd]
    got = run(wrong_cmd, data)
    right = "A 3 +h?i 2 3 2 0 A"
    wrong = "A 3 +h?g 2 3 1 0 -"
    assert right in expected and wrong in got
    assert "A 2 +h+i 2 3 1 0 A" in got and "point " not in got
    try:
        compare("mutant", got, expected)
    except SystemExit as error:
        assert right in str(error) and wrong in str(error)
        print(f"correct passes, mutant rejected: {error}")
    else:
        raise SystemExit("last-arrival mutant passed")


def limits(cmd, work):
    ir = work / "limits.vvair"
    run([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
    args = [ir if arg == HERE / "main.vva" else arg for arg in cmd]
    # Invalid complete inputs must not expose even the opening play.
    bad = [("play hit hit\n".encode() + b"x" * 262144, "input-limit"),
           (b"play hit hit\n\xff", "utf8")]
    for data, reason in bad:
        result = subprocess.run(args, input=data, capture_output=True, timeout=40)
        assert not result.returncode and not result.stderr, result.stderr[:300]
        compare(reason, result.stdout.decode(), f"error 0 0 {reason}\n")
    for n in (512, 513):
        line = "play hit hit".ljust(n)
        target = "tick 1 2 3 1 1 AB\n" if n == 512 else "error 1 1 line-limit\n"
        compare(f"line {n}", run(args, line), target)
    script = ("saved 1\nplay hit guard\nplay left zap\ndeliver A 1 extra\n"
              "saved 2 invalid\nbatch B 1 A -1\nplay hit hit\nbatch B 1 A 1\nfinish\n")
    first, _ = "".join(delayed("saved 1\nplay hit guard\n", 0)).split("cancel 1", 1)
    tail = "".join(delayed("saved 1\nplay hit guard\nbatch B 1 A 1\nfinish\n", 0))
    expected = (first + "error 3 3 action\nerror 4 4 extra\nerror 5 3 execution\n"
                "error 6 5 tick\nerror 7 1 window\n" + tail[len(first):])
    compare("rejected commands leave the pending ticket intact", run(args, script), expected)
    print("complete 5/5 input controls")


def check(args, work):
    rust = work / "witness"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine,
           "--grant", "out", "--grant", "input"]
    if args.limits:
        limits(cmd, work)
        return
    if args.mutation:
        mutation(cmd, work)
        return
    if args.through >= 13 and not (args.functional or args.timings or args.safety):
        import parallel
        parallel.check(run, compare, V, FLAGS, args.engine, HERE / "main.vva", work,
                       fixture, delayed)
        if args.threads:
            return
        limits(cmd, work)
    if args.through >= 12 and not (args.functional or args.timings):
        import safety
        safety.check(run, compare, V, FLAGS, args.engine, work)
        if args.safety:
            return
    if args.through >= 11 and not args.functional:
        import timings
        ir = work / "duel.vvair"
        run([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
        if args.engine == "native":
            bench = [work / "duel"]
            run([V, "build", ir, *FLAGS, "-o", *bench, "--grant", "input", "--grant", "out"])
        else:
            bench = [ir if arg == HERE / "main.vva" else arg for arg in cmd]
        timings.measure(run, compare, bench, rust, args.engine)
        if args.timings:
            print("complete 6/6 timings with Rust")
            return
    if args.through >= 6 and not args.functional:
        mutation(cmd, work)
    rows = "".join(arena())
    compare("Rust arena", run([rust]), rows)
    data = "arena\n"
    if args.through >= 2:
        data += fixture("exact") + "x"*513 + "\n\nexact\n" + "play idle idle\n"*257
        rows += "".join(exact(data.split("\n", 1)[1], 1))
    if args.through >= 3:
        text = fixture("history")
        if args.through >= 4:
            text += fixture("corrections")
            text += fixture("history").replace("history", "saved")
        if args.through >= 5:
            text += fixture("official")
        if args.through >= 6:
            text += fixture("window") + fixture("prediction")
        if args.through >= 7:
            text += fixture("reissue")
            schedules = list(exhaustive())
            assert len(schedules) == 384
            if args.half:
                schedules = schedules[(args.half-1)*192:args.half*192]
            text += "".join(schedules)
        if args.through >= 8:
            text += fixture("batch")
        if args.through >= 9:
            text += fixture("split")
            # The committed view and its effects must agree in all three runs.
            cases = fixture("split").split("saved 3\n")[1:4]
            tails = []
            for case in cases:
                case = case.split("batch B 3 A 3")[0]
                trace = "".join(delayed("saved 3\n" + case, 0))
                tails.append(trace.rsplit("view 3\n", 1)[-1])
            assert len(set(tails)) == 1 and "cancel 1 1 A" in tails[0]
        if args.through >= 10:
            text += fixture("shutdown")
        if args.through >= 13:
            text += fixture("wrap")
        rows += "".join(delayed(text, data.count("\n")))
        data += text
    compare("duel", run(cmd, data), rows)
    print(f"{args.engine} through {args.through} orders {args.half or 'all'} complete, 525/525 arena rows with Rust, {len(rows.splitlines())} trace lines")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--half", type=int, choices=(1, 2))
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--functional", action="store_true")
    sections = {"mutation": 6, "timings": 11, "safety": 12, "threads": 13, "limits": 13}
    for name in sections:
        only.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    for name, stage in sections.items():
        if getattr(args, name) and args.through < stage:
            parser.error(f"--{name} requires --through {stage} or later")
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
        check(args, Path(temp))
