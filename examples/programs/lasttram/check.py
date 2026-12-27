"""Differential test of Last Tram, run from the repository root."""

import difflib
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile


HERE = Path("examples/programs/lasttram")
MAIN = HERE / "main.vva"
LIMIT = 2879


def enumerate_routes(stops, trips, query):
    """Try whole legs, including later visits and returning to a previous stop."""
    source, destination, ready = query

    def visit(stop, at, legs):
        if stop == destination:
            yield at, len(legs), legs
            return
        earliest = at + (stops[stop] if legs else 0)
        for name, calls in trips.items():
            for i, (start, _, departure) in enumerate(calls):
                if start != stop or departure < earliest:
                    continue
                for j in range(i + 1, len(calls)):
                    end, arrival, _ = calls[j]
                    yield from visit(end, arrival, legs + ((name, i, j),))

    return min(visit(source, ready, ()), default=None)


def replay(stops, trips, query, legs):
    """Re-read the raw calls for every leg, even for the previous answer."""
    place, destination, at = query
    lines = []
    total = 0
    for index, (name, i, j) in enumerate(legs):
        if name not in trips:
            return f"old cancelled {index} {name}", None
        calls = trips[name]
        assert 0 <= i < j < len(calls)
        start, _, departure = calls[i]
        assert start == place
        wait = departure - at
        missing = (stops[place] if index else 0) - wait
        if missing > 0:
            return f"old missed {index} {name} {missing}", None
        total += wait
        place, at, _ = calls[j]
        lines.append(f"leg {name} {i} {j} {departure} {at} {wait}")
    assert place == destination
    lines.insert(0, f"route {at} {len(legs)} {max(0, len(legs)-1)} {total}")
    return f"old valid {at}", lines


def oracle(data):
    records = []
    cases = 0
    for session in data.strip().split("\nend\n"):
        stops, trips, cancelled = {}, {}, set()
        query = best = None
        for line in session.splitlines():
            op, name, *args = line.split()
            if op == "stop":
                stops[name] = int(args[0])
                continue
            if op == "trip":
                trips[name] = [(s, int(a), int(d)) for s, a, d in
                               zip(args[::3], args[1::3], args[2::3], strict=True)]
                continue
            cases += 1
            if op == "query":
                ready = int(args[1])
                if not 0 <= ready <= LIMIT:
                    records.append("error time")
                    continue
                query = name, args[0], ready
            else:
                if name in cancelled:
                    records.append("error cancelled")
                    continue
                if name not in trips:
                    records.append("error name")
                    continue
                if op == "cancel":
                    cancelled.add(name)
                    del trips[name]
                else:
                    assert op == "delay"
                    delay = int(args[0])
                    changed = [(s, a + delay, d + delay) for s, a, d in trips[name]]
                    if delay < 0 or any(d > LIMIT for _, _, d in changed):
                        records.append("error time")
                        continue
                    trips[name] = changed
                if query is None:
                    records.append("updated")
                    continue
                if best is None:
                    records.append("old none")
                else:
                    records.append(replay(stops, trips, query, best[2])[0])
            best = enumerate_routes(stops, trips, query)
            if best is None:
                records.append("unreachable")
            else:
                arrive, count, legs = best
                status, lines = replay(stops, trips, query, legs)
                assert status == f"old valid {arrive}" and count == len(legs)
                records.extend(lines)
    return cases, records


def generated():
    rng = random.Random(422030)
    for _ in range(16):
        rows = [f"stop {s} {rng.randrange(4)}" for s in "ABCD"]
        for name in "ZYX":
            now = rng.randrange(5)
            calls = []
            for _ in range(4):
                dwell = rng.randrange(3)
                calls.append(f"{rng.choice('ABCD')} {now} {now + dwell}")
                now += dwell + rng.randrange(1, 4)
            rows.append(f"trip {name} " + " ".join(calls))
        for a in "ABCD":
            for b in "ABCD":
                if a != b:
                    rows.append(f"query {a} {b} {rng.randrange(5)}")
        rows.extend(["delay X 3", "cancel Z"])
        yield "\n".join(rows)

    # Every edge reachable. Transfer minima keep exhaustive replay small.
    rows = [f"stop P{i} 2879" for i in range(24)]
    calls = " ".join(f"P{i} {i} {i}" for i in range(12))
    rows.extend(f"trip T{i} {calls}" for i in reversed(range(24)))
    rows.append("query P0 P11 0")
    rows.extend(["query P0 P0 2879"] * 31)
    yield "\n".join(rows)


def invalid():
    prefix = "stop S 0\nstop D 1\n"
    yield "stop S 2880", "time"
    yield "stop S -1", "time"
    yield "stop S x", "time"
    yield prefix + "trip T S 2879 2880", "time"
    yield prefix + "trip T S 0 4 D 4 4", "order"
    yield prefix + "trip T S 5 4", "order"
    yield prefix + "trip T S 0 0 X 1 1", "name"
    yield prefix + "stop S 0", "name"
    yield prefix + "trip T S 0 0\ntrip T D 1 1", "name"
    yield prefix + "trip T S 0", "syntax"
    yield prefix + "trip T " + " ".join(f"S {i} {i}" for i in range(13)), "limit"
    yield "\n".join(f"stop P{i} 0" for i in range(25)), "limit"
    yield prefix + "\n".join(f"trip T{i} S 0 0" for i in range(25)), "limit"
    yield prefix + "query S D 0\n" * 33, "limit"


def run(engine, source, data, expected=None):
    command = [os.environ["VALVALIA_COMPILER"], "run", str(source), "--engine",
               engine, "--grant", "input", "--grant", "out"]
    result = subprocess.run(command, input=data, capture_output=True, text=True)
    if expected is None:
        return result
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout)
    want = "".join(line + "\n" for line in expected)
    if result.stdout != want:
        diff = difflib.unified_diff(want.splitlines(True), result.stdout.splitlines(True),
                                    "oracle", "program", n=2)
        raise ValueError("".join(diff)[:2000])
    return result


def mutant(engine, folder, data):
    for file in HERE.glob("*.vva"):
        shutil.copy(file, folder)
    search = folder / "search.vva"
    source = search.read_text()
    anchor = "let mut label = self.arena[id];"
    assert source.count(anchor) == 1
    search.write_text(source.replace(anchor, anchor + """
        for &other in &self.at_stop[edge.source] {
            if self.arena[other].arrival < label.arrival {
                return None;
            }
        }"""))
    run(engine, folder / "main.vva", data, ["unreachable"])


def invariant(engine, folder, value):
    source = folder / "probe.vva"
    source.write_text((HERE / "minute.vva").read_text() + """
impl Minute {
    fn scratch(&mut self) { self.value = VALUEusize; }
}
pub fn main(mut input: Stdin, mut out: Stdout) {
    if let Ok(mut minute) = Minute::parse("0") {
        minute.scratch();
        out.write(format!("{}\\n", minute.read()).as_bytes());
    }
}
""".replace("VALUE", str(value)))
    if value == LIMIT:
        run(engine, source, "", ["2879"])
    else:
        result = run(engine, source, "")
        if result.returncode == 0 or "E_CONTRACT sealed invariant is false" not in result.stderr:
            raise ValueError(f"expected invariant refusal, got {result!r}")


def check(engine):
    fixtures = [(HERE / name).read_text().strip()
                for name in ("through.txt", "demo.txt", "ties.txt")]
    schedules = "\nend\n".join([*fixtures, *generated()]) + "\n"
    cases, records = oracle(schedules)
    assert records[:2] == ["route 8 1 0 0", "leg B 0 2 0 8 0"]
    bad = list(invalid())
    data = schedules + "".join("end\n" + text.rstrip() + "\n" for text, _ in bad)
    for text, error in bad:
        if text.count("query") == 33:
            records.extend(["unreachable"] * 32)
        records.append("error " + error)
    expected = cases + len(bad) + 3
    done = 0
    try:
        run(engine, MAIN, data, records)
        done += cases + len(bad)
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as scratch:
            folder = Path(scratch)
            mutant(engine, folder, fixtures[0] + "\n")
            done += 1
            for value in (2879, 2880):
                invariant(engine, folder, value)
                done += 1
    except Exception as error:
        print(f"{engine} expected={expected} completed={done} results={done} failed {error}")
        return 1
    print(f"{engine} expected={expected} completed={done} results={len(records)+3} "
          f"complete {cases} commands, {len(bad)} invalid sessions, "
          "B 0..2 at 8 -> mutant unreachable, 2879 accepted, 2880 E_CONTRACT")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] not in (["interpreter"], ["native"]):
        sys.exit("usage: check.py interpreter|native")
    sys.exit(check(sys.argv[1]))
