"""Render blind prompts or score a frozen set of valvalia edits."""
import argparse
import collections
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent
ENGINES = ("native", "interpreter")
IDIOMS = ("contracts", "sealed", "authority", "par", "suspend", "words")


def tasks():
    cases = {}
    for path in sorted(ROOT.glob("*.toml")):
        for task in tomllib.loads(path.read_text())["task"]:
            key = path.stem + "/" + task["name"]
            assert key not in cases and task["base"].count("@") == 1
            assert ("deny" in task) != ("fault" in task)
            cases[key] = task
    counts = collections.Counter(k.split("/")[0] for k in cases)
    required = {g: 5 for g in IDIOMS} | {"numbers": 10, "slices": 10, "data": 10}
    if counts != required:
        raise ValueError(f"incomplete task set: expected {required}, got {counts}")
    return cases


def source(t, edit):
    return t["base"].replace("@", edit.strip()) + "\n"


def starter(t):
    return source(t, "// BEGIN\n" + t.get("starter", "") + "\n// END") + (
        "fn main() -> i64 { " + t["old"] + " }\n")


def client(t):
    return ("fn prior() -> i64 { " + t["old"] + " }\n"
            "fn edited() -> i64 { " + t["probe"] + " }\n"
            "fn main() -> i64 {\n"
            f"    assert!(prior() == {t['was']});\n"
            "    let answer = edited();\n"
            f"    assert!(answer == {t['want']});\n"
            "    answer\n}\n")


def prompt(cases):
    print("Edit each independent valvalia program once. Replace only the text between "
          "// BEGIN and // END. Preserve the old caller. Do not include markers, comments, "
          "or main. Return one JSON object mapping each task ID to its replacement source "
          "as a JSON string, without Markdown. Use only the supplied documentation.")
    print("Use while loops and plain operations in programs marked --no-library. "
          "They have no standard library methods or traits.")
    print((ROOT / "language.txt").read_text(), end="")
    for key, t in cases.items():
        mode = "library" if t.get("library") else "--no-library"
        print("\n" + key, mode, t["request"], starter(t), sep="\n")


def check_form(t, edit):
    # A small spelling check supplements the executable tests. It cannot prove intent.
    compact = "".join(edit.split())
    return all(word in compact for word in t.get("form", []))


def check(args, engine, t, program, expected, *, test=False):
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "case.vva").write_text(program)
        command = [args.compiler, "test" if test else "run", "case.vva",
                   "--source-dir", directory, "--engine", engine, "--no-store"]
        if t.get("library"):
            command.extend(["--library-dir", args.library])
        else:
            command.append("--no-library")
        try:
            run = subprocess.run(command, capture_output=True, timeout=args.timeout,
                                 stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        output = run.stdout + run.stderr
        if isinstance(expected, int):
            ok = run.returncode == 0 and run.stdout == f"{expected}\n".encode() and not run.stderr
        elif test and expected == "pass":
            ok = (run.returncode == 0 and b"ok 1 tests" in output
                  and b"not noticed in " in output)
        elif test:
            ok = (run.returncode == 1 and expected.encode() in output
                  and b"R0016 a client notices " in output)
        else:
            ok = run.returncode == 1 and re.search(rb"\b" + expected.encode() + rb"\b", output)
        detail = f"exit {run.returncode} " + output.decode(errors="replace").strip()
        return bool(ok), detail


def trials(t, edit, verify):
    if verify:
        yield "start", starter(t), t["was"], False
    code = source(t, edit)
    yield "result", code + client(t), t["want"], False
    if "deny" in t:
        bad, reason = t["deny"]
        yield "deny", code + "fn main() -> i64 { " + bad + " }\n", reason, False
    else:
        before, after, reason = t["fault"]
        # A words fault changes an operation outside the edit. Other faults
        # are frozen negative implementations tested by the same caller.
        if reason.startswith("length "):
            yield "words", code + client(t), "pass", True
            yield "notice", code.replace(before, after, 1) + client(t), reason, True
        else:
            twin = source(t, t["reference"])
            assert twin.count(before) == 1 and before != after, t["name"]
            yield "fault", twin.replace(before, after) + client(t), reason, False


def score(args, cases):
    verify = args.answers is None
    answers = ({key: t["reference"] for key, t in cases.items()} if verify
               else json.loads(args.answers.read_text()))
    if set(answers) - set(cases):
        raise ValueError("unknown task IDs in answers")
    scores = collections.defaultdict(collections.Counter)
    complete = 0
    controls_failed = False
    for key, t in cases.items():
        group = key.split("/")[0]
        edit = answers.get(key)
        passed = []
        ran = isinstance(edit, str) and bool(edit.strip())
        if not ran:
            print(key, "missing")
        else:
            form = check_form(t, edit)
            if not form:
                print(key, "missing requested form")
            for engine in ENGINES:
                success = form
                for label, program, expected, test in trials(t, edit, verify):
                    ok, detail = check(args, engine, t, program, expected, test=test)
                    if not ok:
                        print(key, engine, label, "expected", expected, detail, flush=True)
                        if label == "fault":
                            controls_failed = True
                        if detail == "timeout":
                            ran = False
                        success = False
                if success:
                    passed.append(engine)
        complete += ran
        if len(passed) == 2:
            passed.append("both")
        for name in (group, "valvalia" if group in IDIOMS else "ordinary", "all"):
            scores[name].update(["expected", *passed])
    for group, counts in sorted(scores.items()):
        n = counts["expected"]
        print(group, *(f"{e} {counts[e]}/{n} ({counts[e]/n:.1%})" for e in (*ENGINES, "both")))
    finished = scores["all"]["both"]
    status = ("partial (missing answers or timeout)" if complete != len(cases)
              else "failed (wrong twin)" if controls_failed
              else "failed (reference mismatch)" if verify and finished != len(cases)
              else "complete")
    print(f"{status}, ran {complete}/{len(cases)}, finished {finished}/{len(cases)}")
    return int(status != "complete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", nargs="?")
    parser.add_argument("library", nargs="?")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per invocation")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--answers", type=Path)
    mode.add_argument("--prompt", action="store_true")
    args = parser.parse_args()
    cases = tasks()
    if args.prompt:
        prompt(cases)
        return 0
    if not args.compiler or not args.library:
        parser.error("supply both compiler and library")
    if not Path(args.library).is_dir():
        parser.error("missing library directory")
    return score(args, cases)


if __name__ == "__main__":
    raise SystemExit(main())
