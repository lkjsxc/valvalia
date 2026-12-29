"""Compare one valvalia engine and Rust with written answers and a Python oracle."""
from itertools import product
import oracle
import speed
import ownership
import threads
import argparse
import os
from pathlib import Path
import subprocess
import shutil

HERE = Path(__file__).resolve().parent
OUT = Path("target/deletepreview")
COMPILER = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def graph(source):
    rows = {}
    for entry in source.split(";") if source else ():
        head, *fields = entry.split(",")
        table, name = head.split(":")
        edges = {}
        for value in fields:
            key, action = value.split(":", 1)
            edges[key] = None if action == "-" else tuple(action.split(":"))
        rows[name] = table, edges
    return rows


def index(source):
    rows = graph(source)
    result = ["index"]
    for name, (table, _) in sorted(rows.items()):
        links = sorted(f"{i}.{k}" for i, (_, fields) in rows.items()
                       for k, edge in fields.items() if edge and edge[1] == name)
        result.append(" ".join([f"{table}:{name}", *links]))
    return "\n".join(result)


def least(rows, roots):
    # The intersection of all closed supersets, independent of reach order.
    names = list(rows)
    gone = set(names)
    edges = [(link[1], child) for child, (_, fields) in rows.items()
             for link in fields.values() if link and link[0] == "cascade"]
    for mask in range(1 << len(names)):
        candidate = {x for j, x in enumerate(names) if (mask >> j) & 1}
        if roots <= candidate and all(a not in candidate or b in candidate for a, b in edges):
            gone &= candidate
    return gone


def inputs(name):
    for case in (HERE / f"fixtures/{name}.txt").read_text().splitlines():
        source, ids = case.split("|")
        yield case, graph(source), set(ids.split(",")) if ids else set()


def cases(stage):
    for line in (HERE / "fixtures/validation.txt").read_text().splitlines():
        yield line.split("\t")
    if stage >= 2:
        for case in (HERE / "fixtures/graph.txt").read_text().splitlines():
            yield f"index|{case}", index(case.split("|")[0])

    if stage >= 3:
        for case, rows, roots in inputs("cascade"):
            yield f"cascade|{case}", " ".join(["delete", *sorted(least(rows, roots))])

    if stage >= 4:
        for case, rows, roots in inputs("reasons"):
            best = oracle.paths(rows, roots)
            assert set(best) == least(rows, roots)
            source, ids = case.split("|")
            reverse = ";".join(reversed(source.split(";"))) + "|" + ",".join(reversed(ids.split(",")))
            for version in (case, reverse):
                yield f"reasons|{version}", "\n".join(oracle.reasons(best))
                for name in rows:
                    yield f"why:{name}|{version}", "\n".join(oracle.reasons(best, name))
        yield "why:Q|x:A|A", "error 0 0 unknown-row"

    if stage >= 5:
        for case, rows, roots in inputs("effects"):
            yield f"effects|{case}", "\n".join(oracle.effects(rows, oracle.paths(rows, roots)))

    if stage >= 6:
        for name in ("graph", "cascade", "reasons", "effects"):
            for case, rows, roots in inputs(name):
                yield f"preview|{case}", preview(rows, roots)

    if stage >= 7:
        yield from claims()
    if stage >= 8:
        for case, rows, roots in inputs("rounds"):
            for width in range(1, 5):
                yield f"rounds:{width}|{case}", oracle.rehearsal(rows, roots, width)
        yield "rounds:0|t:A|A", "error 0 0 slots"
        yield "rounds:5|t:A|A", "error 0 0 slots"
    if stage >= 9:
        for case, rows, roots in inputs("groups"):
            for width in range(1, 5):
                yield f"groups:{width}|{case}", preview(rows, roots)

    if stage >= 10:
        yield from retries()


def refreshed(rows, roots):
    text = preview(rows, roots)
    return text + ("\nrefreshed" if "allowed" in text.splitlines() else "")


def retries():
    allowed, blocked = inputs("retry")
    for i, fault in enumerate(("missing", "duplicate", "depth", "export", "request",
                                "phase", "progress", "slot", "step-missing", "step-phase")):
        case, rows, roots = (allowed, blocked)[i % 2]
        reason = fault.removeprefix("step-")
        yield (f"retry:{i%4+1}:{fault}|{case}",
               f"reject {reason}\nretry\n" + refreshed(rows, roots))
    for step in (False, True):
        for fault, reason in (("omit", "missing-field"), ("repeat", "repeated-field"),
                              ("redirect", "source" if step else "bad-edit")):
            case, rows, roots = allowed if step else blocked
            key = ("step-" if step else "") + fault
            yield f"retry:2:{key}|{case}", f"reject {reason}\nretry\n" + refreshed(rows, roots)
    for case, rows, roots in inputs("refresh"):
        yield f"retry:2:missing|{case}", "reject missing\nretry\n" + refreshed(rows, roots)
    yield "retry:2:omit|t:A|A", "error 0 0 no-payload"
    yield "retry:2:step-repeat|t:A|A", "error 0 0 no-payload"
    case, rows, roots = allowed
    yield f"retry:2:late|{case}", "reject depth\nretry\n" + refreshed(rows, roots)
    yield "retry:3:late|t:A|A", "error 0 0 no-next-depth"
    for old in ("t:A;t:C,p:cascade:A", "t:A"):
        yield f"replace:2|{case}|{old}", "reject export\nretry\n" + refreshed(rows, roots)
    same_depth = "t:R;t:X,f:clear:R;t:S"
    alternate = (same_depth + "|R", graph(same_depth), {"R"})
    for case, rows, roots in (allowed, blocked, alternate):
        second = list(rows)[-1]
        first = oracle.preview(rows, oracle.paths(rows, roots), cancel=True)
        yield (f"cancel:3|{case}|{second}",
               "\n".join(first) + "\nnext\n" + refreshed(rows, {second}))
    yield "retry:3:step-missing|t:A|", "error 0 0 no-depth"
    yield "retry:3:unknown|t:A|", "error 0 0 fault"


def claims():
    originals = []
    for case, rows, roots in inputs("claims"):
        good = preview(rows, roots).replace("\n", "/")
        originals.append((case, good))
        yield f"verify|{case}|{good}", "verified"
    for i, old, new in [
        (0, "/allowed", "/delete B 1 C p/delete C 2 B p/allowed"),
        (0, "/delete A 0 - -", ""),
        (1, "delete C 1 A q", "delete C 2 B p"),
        (1, "/delete C 1 A q", ""),
        (1, "delete B 1 A p", "delete B 0 - -"),
        (1, "delete B 1 A p", "delete B 999999999999999999999999 A p"),
        (1, "delete B 1 A p", "delete B 1 A p/delete B 1 A p"),
        (2, "/clear B z A", ""),
        (2, "row t B 2", "row t B 1"),
        (2, "z:-", "z:clear:A"),
        (2, "/removed t A", ""),
        (3, "/block B z A", ""),
        (3, "blocked", "allowed"),
        (4, "delete B 1 A a", "delete B 1 A z"),
        (4, "delete B 1 A a", "delete B 1 A a/extra"),
        (4, "delete B 1 A a", "delete B 01 A a"),
        (4, "delete A 0 - -/delete B 1 A a", "delete B 1 A a/delete A 0 - -"),
        (5, "row t X 0 link:clear:R", "row t X 1 link:-"),
        (5, "row p R 0", "row t R 0"),
        (5, "link:clear:R w:-", "link:clear:R"),
        (5, "block Z u R", "block Z u Q"),
        (6, "removed p R", "removed p T"),
        (6, "f:cascade:T", "f:block:T"),
        (6, "y:block:T", "y:block:S"),
        (6, "e:-", "e:clear:S"),
        (7, "allowed", "allowed/"),
        (8, "clear B a A/block B z A", "block B z A/clear B a A"),
        (8, "a:clear:A", "a:-"),
        (9, "clear C z A", "clear B z A"),
        (9, "row t C 2", "row t C 02"),
    ]:
        case, good = originals[i]
        assert old in good
        yield f"verify|{case}|{good.replace(old, new)}", "invalid"
    source = "t:A;t:B,lock:block:A;t:C,p:clear:A"
    rows = graph(source)
    yield f"again|{source}|A|B,A", preview(rows, {"A"}) + "\nnext\n" + preview(rows, {"A", "B"})
    yield f"again|{source}|B|A", "error 0 0 first-allowed"
    yield f"again|{source}|A|X", "error 0 1 unknown-root"


def preview(rows, roots):
    best = oracle.paths(rows, roots)
    assert set(best) == least(rows, roots)
    return "\n".join(oracle.preview(rows, best))


def exhaustive():
    choices = ["-"] + [rule + ":" + name for rule in ("cascade", "clear", "block")
                       for name in "ABC"]
    for triple in product(choices, repeat=3):
        source = ";".join(f"t:{name},f:{value}" for name, value in zip("ABC", triple))
        rows = graph(source)
        for ids in ("A", "A,B"):
            yield f"preview|{source}|{ids}", preview(rows, set(ids.split(",")))


def boundary_cases():
    rows = ";".join(f"x:R{i}" for i in range(256))
    yield f"validate|{rows}|R0", "valid 256 1"
    yield f"validate|{rows};x:R256|", "error 257 0 rows"
    yield "x" * 131073, "error 0 0 record"


def run(argv, data=b"", timeout=180):
    p = subprocess.run(argv, input=data, capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"{argv} exit {p.returncode}\n{p.stderr.decode(errors='replace')}")
    return p.stdout


def compare(label, result, wanted):
    if result != wanted:
        a, b = result.split(b".\n"), wanted.split(b".\n")
        i = next(i for i in range(max(len(a), len(b))) if a[i:i+1] != b[i:i+1])
        raise AssertionError(f"{label} case {i+1} got {a[i:i+1]!r} expected {b[i:i+1]!r}")


def mutation(command, stage):
    scratch = OUT / "early"
    scratch.mkdir(exist_ok=True)
    for module in HERE.glob("*.vva"):
        shutil.copyfile(module, scratch / module.name)
    path = scratch / "survivors.vva"
    before = path.read_text()
    # Keep a block observed when its target disappears at an earlier depth.
    guard = "if depth[child] != UNSEEN {"
    assert before.count(guard) == 1
    path.write_text(before.replace(guard, "if depth[child] != UNSEEN && "
                    "!(link.rule == Rule::Block && depth[link.to] < depth[child]) {"))
    pair = list(inputs("effects"))[:2]
    mode = "preview" if stage >= 6 else "effects"
    answer = oracle.preview if stage >= 6 else oracle.effects
    data = "".join(f"{mode}|{case}\n" for case, _, _ in pair).encode()
    expected = ["\n".join(answer(rows, oracle.paths(rows, roots))) + "\n"
                for _, rows, roots in pair]
    wrong = run([*command[:2], scratch / "main.vva", *command[3:]], data)
    bad, control, end = wrong.decode().split(".\n")
    assert not end and control == expected[1] and bad != expected[0]
    before, after = expected[0].split("allowed\n")
    if stage >= 6:
        assert after == "removed t A\nremoved t C\nremoved t B\n"
        after = "row t A 0\nrow t B 0 lock:block:A p:cascade:C\nrow t C 0 p:cascade:A\n"
    assert bad == before + "block B lock A\nblocked\n" + after
    (OUT / "mutant").write_bytes(wrong)
    print("Early block mutant differs only by B.lock and denied status, control unchanged")


def check(engine, stage, limits, full, size, workers):
    OUT.mkdir(parents=True, exist_ok=True)
    rust = OUT / "reference"
    run(["rustc", *(["-O"] if size else []), "--edition=2024", "-Awarnings", HERE / "reference.rs", "-o", rust])
    command = [COMPILER, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    timed = [*command, "--entry", "timed", "--grant", "clock"]
    if size:
        return speed.compare(engine, size, 2, timed, rust, graph, run, OUT)
    def scoped():
        threads.check(engine, COMPILER, FLAGS, GRANTS, HERE / "main.vva", OUT,
                      rust, run, compare, inputs, preview, retries)
    if workers:
        return scoped()
    if stage >= 13 and not full:
        command += ["--grant", "threads=1"]
    examples = list(exhaustive() if full else cases(stage))
    if full:
        assert len(examples) == 2000
    if limits:
        examples.extend(boundary_cases())
    data = "".join(line + "\n" for line, _ in examples).encode()
    expected = "".join(answer + "\n.\n" for _, answer in examples).encode()
    (OUT / "input").write_bytes(data)
    (OUT / "expected").write_bytes(expected)
    for label, argv in [("Rust", [rust]), (engine, command)]:
        got = run(argv, data, timeout=2400 if full or limits else 180)
        (OUT / label).write_bytes(got)
        compare(label, got, expected)
    if stage >= 5 and not full:
        mutation(command, stage)
    if stage >= 11 and not full:
        speed.compare(engine, 4, 2, timed, rust, graph, run, OUT)
    if stage >= 12 and not full:
        ownership.check(engine, COMPILER, FLAGS, HERE, OUT, run)
    if stage >= 13 and not full:
        scoped()
    scope = "exhaustive" if full else f"through {stage}"
    print(f"PASS {engine} {scope}, {len(examples)} replies match Rust and Python")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--limits", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--threads", action="store_true")
    mode.add_argument("--exhaustive", action="store_true")
    mode.add_argument("--speed", type=int, choices=range(3, 257), metavar="ROWS")
    args = parser.parse_args()
    if args.threads and args.through < 13 or args.speed and args.through < 11:
        parser.error("use --through 13 for --threads and at least 11 for --speed")
    if args.limits and (args.threads or args.speed):
        parser.error("--limits requires a cumulative or exhaustive run")
    if args.exhaustive and args.through < 6:
        parser.error("use at least --through 6 for --exhaustive")
    try:
        check(args.engine, args.through, args.limits, args.exhaustive, args.speed, args.threads)
    except Exception:
        print(f"FAILED {args.engine} incomplete run with {vars(args)}", flush=True)
        raise
