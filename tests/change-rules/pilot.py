"""Run the four planner comparisons in private, disposable histories."""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOMAIN = [(e, c) for e in range(1, 33) for c in range(1, 9)]
TRAINING = {
    "plus": "d + 2i64",
    "commuted": "2i64 + d",
    "loss": "d + 2i64 - d / 33i64",
    "trap": "d + 2i64 + 0i64 / (33i64 - d)",
}


def invoke(*args, data=b"", env=None, allow_trap=False):
    result = subprocess.run(args, input=data, capture_output=True, env=env, timeout=660)
    # History submit and join forward the candidate test output on stderr.
    if result.returncode or (result.stderr and env is None):
        if not (allow_trap and result.returncode == 1
                and result.stderr.endswith(b"main.vva:7: R0002 division by zero\n")):
            raise RuntimeError(f"{args}: {result.returncode} {result.stderr!r} {result.stdout!r}")
    return result


def build_history(tool, root):
    for name in ("main", "put", "submit", "join_guarded_v1", "verify"):
        source = "main" if name == "main" else "revision"
        grants = ["output", "errors", "status", "root=env:VALVALIA_HISTORY_STATE"]
        if name != "verify":
            grants += ["input"]
        if name == "put":
            grants += ["tree=env:VALVALIA_HISTORY_TREE", "requests=env:VALVALIA_HISTORY_REQUESTS"]
        if name in ("submit", "join_guarded_v1"):
            grants += ["scratch=env:VALVALIA_HISTORY_SCRATCH", "view=env:VALVALIA_HISTORY_SCRATCH",
                       "sink", "entropy", f"compiler={tool}"]
        invoke(tool, "build", ROOT / f"examples/history/{source}.vva", "--library-dir", ROOT / "library",
               "--entry", name, *(a for g in grants for a in ("--grant", g)), "-o", root / name, "--no-store")


def guarded_join(root, folder, trees):
    for name in ("state", "scratch", "none"):
        (folder / name).mkdir()
    env = dict(os.environ, VALVALIA_HISTORY_STATE=str(folder / "state"),
               VALVALIA_HISTORY_SCRATCH=str(folder / "scratch"))

    def call(name, line, pattern):
        result = invoke(root / name, data=(line + "\n").encode(), env=env)
        reply = result.stdout.decode()
        assert re.fullmatch(pattern + "\n", reply), (name, reply, result.stderr)
        if name in ("submit", "join_guarded_v1"):
            assert b"ok 2 tests\n" in result.stderr, result.stderr
        assert not any((folder / "scratch").iterdir())
        return reply.split()[-1]

    def put(tag, requests, parent):
        env.update(VALVALIA_HISTORY_TREE=str(trees[tag]), VALVALIA_HISTORY_REQUESTS=str(folder / requests))
        return call("put", parent, "revision [a-f0-9]{64}")

    base = put("O", "none", "none")
    initial = call("main", f"init plan {base}", "written 0 [a-f0-9]{64}")
    a = put("A", "review", base)
    tip = call("submit", f"A {initial} {a} review", "written 1 [a-f0-9]{64}")
    b = put("B", "training", base)
    joined = put("J", "training", a)
    callers = ["ir:adjusted", "ir:main", "ir:observe", "ir:planner::schedule", "ir:schedules_from_friday"]
    reach = json.dumps(callers, separators=(",", ":"))
    call("join_guarded_v1", f"J {tip} {joined} {b} reach={reach} training", "written 2 [a-f0-9]{64}")
    call("verify", "", "verified 2")


def prepare(folder, review, training):
    trees = {tag: folder / tag for tag in "OABJ"}
    shutil.copytree(HERE / "planner", trees["O"])
    for name in ("model", "core", "validate", "planner"):
        shutil.copy(ROOT / f"examples/schedule_units/{name}.vva", trees["O"])
    planner = trees["O"] / "planner.vva"
    source = planner.read_text()
    call = "effort_days(task.duration, project.people[owner].capacity)"
    assert source.count(call) == 1
    planner.write_text(source.replace(call, f"crate::adjusted({call})"))

    for owner, body, edges in (("review", review, ["OA"]), ("training", training, ["OB", "AJ"])):
        replacement = "{ " + body + " }"
        request = dict(op="replace-body", id="value@" + owner, source=replacement)
        (folder / owner).mkdir()
        (folder / owner / "1.json").write_text(json.dumps(dict(version=1, operations=[request])))
        for parent, child in edges:
            shutil.copytree(trees[parent], trees[child])
            path = trees[child] / "main.vva"
            prefix = f"pub fn {owner}(d: i64) -> i64 "
            text = path.read_text()
            assert text.count(prefix + "{ d }") == 1
            path.write_text(text.replace(prefix + "{ d }", prefix + replacement))
    return trees


def check_note(tool, trees):
    note = json.loads(invoke(tool, "certificate", trees["J"] / "main.vva", "--against",
                             trees["O"] / "main.vva", "--format", "note-json",
                             "--limit", "1000", "--no-store").stdout)
    assert not note["counts"]["omitted"]
    for name in ("affected", "unknown", "unaffected"):
        part = note["impact"][name]
        assert not part["omitted"] and part["count"] == len(part["instances"])
    assert sorted((c["kind"], c["identity"]) for c in note["changes"]) == [
        ("instance", "ir:review"), ("instance", "ir:training")]
    assert {"ir:adjusted", "ir:planner::schedule", "ir:observe", "ir:main"} <= set(
        note["impact"]["affected"]["instances"])


def observe(tool, tree, engine, inputs):
    # The last begin without days belongs to the trap. Resume after that key.
    rows = {}
    while inputs:
        result = invoke(tool, "run", tree, "--engine", engine, "--no-store",
                        data=inputs, allow_trap=True)
        lines = iter(result.stdout.decode().splitlines())
        assert result.stdout
        trapped = False
        for line in lines:
            key, inputs = inputs[0], inputs[1:]
            e, c = DOMAIN[key]
            assert line == f"begin {e} {c}" and key not in rows
            answer = next(lines, None)
            if answer is None:
                trapped = True
                rows[key] = None
            else:
                assert re.fullmatch(r"days [1-9][0-9]*", answer)
                rows[key] = int(answer.split()[1])
        assert trapped == bool(result.returncode) and (trapped or not inputs)
    return rows


def parameters(rows, gains):
    if any(set(stream) != set(range(256)) for stream in rows.values()):
        return ["hold"]
    review, training = gains
    failures = []
    for i, base in rows["O"].items():
        for tag, gain in (("A", review), ("B", training), ("J", review + training)):
            if base is None or rows[tag][i] != base + gain:
                failures.append(f"refuse {i} {tag}")
    return failures or ["accept"]


def rules(tool, engine, rows, gains):
    data = bytearray(gains)
    for corner, tag in enumerate("OABJ"):
        for key, days in rows[tag].items():
            data.extend((corner, key, 0 if days is None else days))
    return invoke(tool, "run", HERE / "check.vva", "--engine", engine, "--no-store",
                  "--grant", "input", "--grant", "output", data=data).stdout.decode().splitlines()


def compare(tool, engine, trees, policy, review, variant):
    rows = {}
    for tag, tree in trees.items():
        tests = invoke(tool, "test", tree, "--engine", engine, "--jobs", "1", "--no-store")
        assert tests.stdout.startswith(b"ok 2 tests\n")
        rows[tag] = observe(tool, tree, engine, bytes(range(256)))
    for effort, capacity, *expected in policy["examples"]:
        key = DOMAIN.index((effort, capacity))
        assert [rows[t][key] for t in "OABJ"] == expected

    # Independent oracle for every corner, including normal results after a trap.
    defects = {}
    for i, (e, c) in enumerate(DOMAIN):
        base = (e + c - 1) // c
        d = base + review
        want = actual = d + 2
        if variant == "loss":
            actual -= d // 33
        if variant == "trap" and d == 33:
            actual = None
        assert [rows[t][i] for t in "OABJ"] == [base, d, base + 2, actual], (i, variant)
        if actual != want:
            defects[i] = want
    assert parameters(rows, policy["parameters"]) == ([f"refuse {i} J" for i in defects] or ["accept"])
    expected = [f"refuse {i} {edge}" for i in defects for edge in ("BJ", "AJ")]
    verdict = rules(tool, engine, rows, policy["rules"])
    assert verdict == (expected or ["accept"]), (variant, verdict)
    for key, want in defects.items():
        e, c = DOMAIN[key]
        got = rows["J"][key] or "main.vva:7 R0002"
        print(engine, review, variant, f"effort={e} capacity={c} want={want} got={got} BJ AJ", flush=True)
    if variant == "plus":
        for tag in "OABJ":
            partial = rows.copy()
            partial[tag] = observe(tool, trees[tag], engine, bytes(i for i in range(256) if i != 248))
            assert partial[tag] == {i: days for i, days in rows[tag].items() if i != 248}
            assert parameters(partial, policy["parameters"]) == ["hold"]
            assert rules(tool, engine, partial, policy["rules"]) == ["hold"]
    return rows


def run_case(tool, root, phase, review, variant):
    policy = json.loads((HERE / f"{phase}.json").read_text())
    folder = root / f"{phase}-{variant}"
    trees = prepare(folder, policy["review"], TRAINING[variant])
    guarded_join(root, folder, trees)
    check_note(tool, trees)
    native = compare(tool, "native", trees, policy, review, variant)
    interpreted = compare(tool, "interpreter", trees, policy, review, variant)
    assert native == interpreted
    print(folder.name, "ok", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, nargs="?", default=ROOT / "target/valvalia")
    parser.add_argument("--jobs", type=int, default=min(4, len(os.sched_getaffinity(0))))
    args = parser.parse_args()
    if not __debug__:
        parser.error("Python assertions must be enabled")
    tool = args.compiler.resolve()
    cases = [(phase, gain, v) for phase, gain in (("first", 1), ("repeat", 2)) for v in TRAINING]
    completed = 0
    start = time.monotonic()
    try:
        (ROOT / "target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / "target", prefix="rules-") as tmp:
            root = Path(tmp)
            tests = invoke(tool, "test", HERE / "check.vva", "--jobs", "1", "--no-store")
            assert tests.stdout == b"ok 4 tests\n"
            build_history(tool, root)
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                for _ in pool.map(lambda case: run_case(tool, root, *case), cases):
                    completed += 1
    except BaseException as exc:
        print(f"failed expected=8 completed={completed} results={completed} reason={exc!r}")
        raise
    print(f"complete expected=8 completed={completed} results={completed} seconds={time.monotonic()-start:.2f}")


if __name__ == "__main__":
    main()
