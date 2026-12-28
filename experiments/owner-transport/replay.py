"""Replay the finite source and admitted-IR controls on both engines."""
from contextlib import redirect_stdout
from dataclasses import dataclass, replace
from hashlib import sha256
from io import StringIO
from pathlib import Path
import tempfile

from derive import Trial, approvals, options, report
from promise import Caller, Relation
from reader import Claim, Reader, path

HERE = Path(__file__).resolve().parent
WRAPPER = Claim("advance", "columns", "through_call")
REVERSED = ("refused", "columns out.0.0 approved input.0.1 got input.2.1")
ORDINARY = ("refused", "columns out.0.0 approved input.2.1 got input.0.1")
TAGS = ("out.0.0 expected input.0.1 got input.0.2, "
        "out.0.1 expected input.0.2 got input.0.0, "
        "out.0.2 expected input.0.0 got input.0.1")
MIRROR = ("out.0.0 expected input.0.2 got input.0.1, "
          "out.0.1 expected input.0.0 got input.0.2, "
          "out.0.2 expected input.0.1 got input.0.0")
CLAIMS = {
    "advance_columns": ("accepted", "6 owners"),
    "collide_axes": ("accepted", "4 owners"),
    "cross_layers": ("accepted", "6 owners"),
    "through_call": ("accepted", "6 owners"),
    "backwards_tags": ("refused", TAGS),
    "wrong_axis": ("refused", "out.0.0 expected input.0.1 got input.0.0, "
                   "out.0.1 expected input.0.0 got input.0.1, "
                   "out.1.0 expected input.1.0 got input.1.1, "
                   "out.1.1 expected input.1.1 got input.1.0"),
    "stale_streams": ("refused", "out.1.1.0 expected input.1.1.1 got input.1.1.0, "
                      "out.1.1.1 expected input.1.1.0 got input.1.1.1"),
    "again": ("unknown", "recursive call to fn #14"),
    "lent": ("unknown", "unresolved loan in fn #44 at @105:20"),
    "composed": ("accepted", "6 owners"),
}
TRAP = b"expanded.vva:99: R0008 stack exhausted\n"
PROBES = {
    "expanded": dict(original_pages=462351, generated_pages=462351, main=462351,
                     wrong_pages=624351, repeated=222111, wrong_repeated=222111,
                     original_velocity=3124, generated_velocity=3124, wrong_velocity=1342,
                     original_panes=415263, generated_panes=415263, wrong_panes=415236,
                     recursion=TRAP, loan=462351, composition=462351,
                     mirror_reference=264351, mirror_call=426351),
    "helper": dict(original_pages=462351, main=624351, repeated=222111),
    "retarget": dict(main=624351, generated_pages=462351),
    "conversion": dict(original_pages=264351, main=426351, repeated=222111),
    "coordinated": dict(original_pages=264351, main=264351, repeated=222111,
                        wrong_pages=264351, wrong_repeated=222111),
}


def expect(ok, reason):
    if not ok:
        raise AssertionError(reason)


def body(data, name):
    token = f'fn "{name}" '.encode()
    expect(data.count(token) == 1, name)
    return token + data.split(token)[1].split(b"endfn\n")[0] + b"endfn\n"


def change(data, name, old, new):
    fn = body(data, name)
    expect(fn.count(old) == 1 and data.count(old) == 1, f"site drift in {name}")
    return data.replace(old, new)


def execute(trial, name, data, entries=None):
    file = name + ".vvair"
    expect((trial.directory / file).read_bytes() == data, f"admitted bytes changed: {file}")
    print(file, sha256(data).hexdigest())
    if entries is None:
        entries = PROBES[name]
    for entry in entries:
        expected = PROBES[name][entry]
        for engine in ("interpreter", "native"):
            command = ("run", file, "--entry", entry, "--engine", engine)
            if expected == TRAP:
                trial.run(*command, "--stack-bytes", "65536", trap=TRAP)
            else:
                got = trial.run(*command)
                expect(got == f"{expected}\n".encode(), f"{command} got {got!r}")
            yield 1
        print(name, entry, "interpreter and native", expected if expected != TRAP else "R0008:99")


@dataclass(frozen=True)
class Case:
    label: str
    program: str
    caller: str
    offers: tuple
    expected: tuple
    entries: tuple = ("original_pages", "main", "repeated")


def caller_cases():
    source = (HERE / "caller.vva").read_text(encoding="ascii")
    tags = "(r.0.1, r.1.1, r.2.1)"
    expect(source.count(tags) == 1, "caller edit site")
    changed = source.replace(tags, "(r.2.1, r.1.1, r.0.1)")
    initial = Relation(0, 1, 10, (HERE / "columns.map").read_text(encoding="ascii"))
    paired = Relation(0, 1, 10, (HERE / "reversed.map").read_text(encoding="ascii"))
    ok = CLAIMS["through_call"]
    mismatch = ("refused", "columns out.0.0 caller input.0.1 producer input.2.1")
    yield Case("original", "expanded", source, (initial,), ok)
    yield Case("coordinated", "coordinated", source, (paired,), mismatch)
    for label, fragment in (("ordinary", source), ("reversed", changed)):
        if label == "reversed":
            yield Case("approved", "coordinated", fragment, (paired,), ok)
        yield Case(label + "-missing", "coordinated", fragment, (),
                   ("refused", "missing relation for through_call"))
        yield Case(label + "-duplicate", "coordinated", fragment, (paired, paired),
                   ("refused", "expected one relation for through_call, got 2"))
        yield Case(label + "-retarget", "coordinated", fragment, (replace(paired, candidate=11),),
                   ("refused", "candidate through_call requires #10, got #11"),
                   ("original_pages", "main", "repeated", "wrong_pages", "wrong_repeated"))
    yield Case("helper", "coordinated", changed, (replace(paired, candidate=7),),
               ("refused", "candidate through_call requires #10, got #7"))
    yield Case("conversion", "coordinated", changed, (replace(paired, via=2),),
               ("refused", "conversion columns requires #1, got #2"))
    yield Case("operation", "coordinated", changed, (replace(paired, operation=1),),
               ("refused", "operation advance requires #0, got #1"))
    yield Case("old-producer-map", "coordinated", changed, (initial,), REVERSED)
    yield Case("approved-again", "coordinated", changed, (paired,), ok)
    yield Case("restored", "coordinated", source, (paired,), mismatch)
    yield Case("restored-both", "expanded", source, (initial,), ok)
    yield Case("wrong-tail", "expanded", source.replace("r.1.0, r.2.0", "r.2.0, r.1.0"),
               (initial,), ("refused", "columns out.1.1 caller input.2.0 producer input.1.0"))
    yield Case("duplicate-owner", "expanded", source.replace("r.2.0", "r.1.0"),
               (initial,), ("refused", "invalid caller origin at out.1.2"))
    yield Case("extra-demand", "expanded", source + source[source.index("#["):], (initial,),
               ("refused", "expected one caller map and one requirement"))
    for candidate, number, entry in (("again", 14, "recursion"), ("lent", 15, "loan")):
        yield Case(candidate, "expanded", source.replace("through_call", candidate),
                   (replace(initial, candidate=number),), CLAIMS[candidate], (entry,))


def check_promises(trial, cases, original, paired):
    # Reviewed separately from the producer. The type aliases disappear in IR.
    caller = Caller(dict(advance=0, columns=1, through_call=10, again=14, lent=15),
                    dict(Rows=19, Banks=21))
    programs = {"expanded": original, "coordinated": paired}
    for case in cases:
        data = programs[case.program]
        previous = caller.reader.unit
        before = previous.traces.copy() if previous else {}
        same = caller.reader.data == data
        answer = caller.check(data, case.caller, case.offers)
        # Stop immediately on any publication from a failed batch or stale verdict.
        expect(bool(answer.mapping) == (case.expected[0] == "accepted"),
               f"unexpected publication for {case.label}: {answer}")
        expect((answer.verdict, answer.detail) == case.expected,
               f"{case.label}: got {answer}, expected {case.expected}")
        unit = caller.reader.unit
        expect((unit is previous) == same, "cache did not follow the admitted bytes")
        if same:
            expect(all(unit.traces[n] is old for n, old in before.items()), "lost warm traces")
        if case.label in ("original", "coordinated"):
            expect(set(unit.traces) == {0, 1, 7, 10}, "missing call trace")
            expect(b"@131:26 call 2 10 1\n" in body(data, "main")
                   and b"@133:30 call 2 10 1\n" in body(data, "repeated"), "probe retargeted")
        if case.label == "coordinated":
            expect(unit.names["mirrored"] == 2, "conversion index drift")
            # Both substitute candidates have the right type, map and equation.
            for number, name in ((7, "advance_columns"), (11, "backwards_tags")):
                claim = Claim("advance", "columns", name)
                control = Reader().audit(data, claim, case.offers[0].approved)
                expect(unit.names[name] == number and control.verdict == "accepted",
                       f"weak substitution control: {name}")
        if answer.mapping:
            rows = [f"out{path(q)} <- input{path(p)}" for q, p in answer.mapping]
            expect(["columns", *rows] == case.offers[0].approved.splitlines(),
                   f"published a different relation for {case.label}")
        print("caller", case.label, answer.verdict, answer.detail, "published", len(answer.mapping))
        yield from execute(trial, case.program, data, case.entries)


def verify(trial, cases):
    maps = approvals([HERE / name for name in ("columns.map", "by_axis.map", "by_kind.map")])
    ordinary = maps["columns"]
    reverse = approvals([HERE / "reversed.map"])["columns"]
    for label, text in (("ordinary", ordinary), ("reverse", reverse)):
        print(label, sha256(text.encode()).hexdigest())
    files = [HERE / name for name in ("basis.vva", "requests.vva", "controls.vva")]
    data, claims = trial.expand(files)
    expect([c.candidate for c in claims] == list(CLAIMS) and WRAPPER in claims, "claim drift")
    reader = Reader()

    def check(unit, claim, expected, approved=None):
        if approved is None:
            answer = reader.equation(unit, claim)
            label = "equation"
        else:
            answer = reader.audit(unit, claim, approved)
            label = claim.via + ".map" if approved == maps[claim.via] else "changed map"
            if approved == reverse:
                label = "reversed.map"
        expect(bool(answer.mapping) == (approved is not None and expected[0] == "accepted"),
               f"unexpected publication for {claim}: {answer}")
        if answer.mapping:
            rows = [f"out{path(q)} <- input{path(p)}" for q, p in answer.mapping]
            expect([claim.via, *rows] == approved.splitlines(), "published a different map")
        print(claim.candidate, "via", claim.via, label, answer.verdict, answer.detail)
        expect((answer.verdict, answer.detail) == expected, f"{claim} expected {expected}")

    def warm(unit, approved, expected):
        before = reader.unit.traces.copy()
        expect(set(before) == {0, 1, 7, 10}, "expected operation, map, helper and wrapper")
        check(bytes(bytearray(unit)), WRAPPER, expected, approved)
        expect(all(reader.unit.traces[i] is old for i, old in before.items()),
               "identical admission did not reuse traces")

    conversion_edit = ("columns", b"@20:6 struct 16 13 14 15\n", b"@20:6 struct 16 15 14 13\n")
    helper_edit = ("advance_columns", b"@61:6 struct 16 13 14 15\n", b"@61:6 struct 16 14 15 13\n")
    accepted = CLAIMS["through_call"]
    check(data, WRAPPER, accepted)
    traces = reader.unit.traces.copy()
    warm(data, ordinary, accepted)
    warm(data, reverse, ORDINARY)
    warm(data, ordinary, accepted)
    # Reject an incomplete list, a repeated owner, and a valid but wrong tail.
    warm(data, ordinary.rsplit("\n", 2)[0], ("refused", "columns needs 6 approved paths"))
    warm(data, ordinary.replace("input.2.0", "input.1.0"),
         ("refused", "columns invalid approved path at out.1.2"))
    swapped = ordinary.replace("input.1.0\nout.1.2 <- input.2.0", "input.2.0\nout.1.2 <- input.1.0")
    warm(data, swapped, ("refused", "columns out.1.1 approved input.2.0 got input.1.0"))

    helper = trial.admit("helper.vvair", change(data, *helper_edit))
    wrapper = body(data, "through_call")
    expect(wrapper == body(helper, "through_call"), "wrapper changed")
    print("fixed wrapper", sha256(wrapper).hexdigest())
    # Stop here on any stale answer, including a positive for a changed callee.
    check(helper, WRAPPER, ("refused", TAGS))
    warm(helper, ordinary, ("refused", TAGS))
    expect(all(reader.unit.traces[i] is not old for i, old in traces.items()),
           "a trace survived the unit change")
    yield from execute(trial, "helper", helper)
    check(data, WRAPPER, accepted, ordinary)
    check(data, Claim("advance", "mirrored", "through_call"), ("refused", MIRROR))
    check(data, WRAPPER, accepted, ordinary)

    redirected = change(data, "through_call", b"@78:38 call 2 7 1\n", b"@78:38 call 2 11 1\n")
    retarget = trial.admit("retarget.vvair", redirected)
    check(retarget, WRAPPER, ("refused", TAGS), ordinary)
    expect(set(reader.unit.traces) == {0, 1, 10, 11}, "wrong call target")
    yield from execute(trial, "retarget", retarget)
    conversion = trial.admit("conversion.vvair", change(data, *conversion_edit))
    check(conversion, WRAPPER, ("refused", MIRROR))
    warm(conversion, ordinary, REVERSED)
    warm(conversion, reverse, ("refused", MIRROR))
    yield from execute(trial, "conversion", conversion)

    pair = trial.admit("coordinated.vvair", change(helper, *conversion_edit))
    expect(pair == change(conversion, *helper_edit) and wrapper == body(pair, "through_call"),
           "coordinated edit changed more than the two sites")
    check(pair, WRAPPER, accepted)
    warm(pair, ordinary, REVERSED)
    yield from execute(trial, "coordinated", pair)
    warm(pair, reverse, accepted)
    warm(pair, ordinary, REVERSED)
    warm(pair, reverse, accepted)
    yield from execute(trial, "coordinated", pair)

    # A failed map also withholds the successful sibling from the source tool's report.
    output = StringIO()
    with redirect_stdout(output):
        status = report(reader, pair, [claims[1], WRAPPER], maps)
    expect(status == 1 and output.getvalue() == f"through_call refused {REVERSED[1]}\n",
           "failed map leaked a claim in the batch report")
    print("failed batch withheld all claims")

    for claim in claims:
        check(data, claim, CLAIMS[claim.candidate], maps[claim.via])
    yield from execute(trial, "expanded", data)
    yield from check_promises(trial, cases, data, pair)


def main():
    args = options().parse_args()
    total = 2 * (sum(map(len, PROBES.values())) + len(PROBES["coordinated"]))
    completed = 0
    try:
        cases = list(caller_cases())
        expect(cases, "missing caller cases")
        total += 2 * sum(len(c.entries) for c in cases)
        print("compiler", sha256(args.compiler.read_bytes()).hexdigest())
        target = Path("target")
        target.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as directory:
            for count in verify(Trial(Path(directory), args.compiler, args.pace), cases):
                completed += count
        expect(completed == total and total > 0, "incomplete run")
    except BaseException as exc:
        print(f"expected {total} engine runs, completed {completed}, failed: {exc}")
        raise
    print(f"{len(CLAIMS)} source claims, two approvals for columns, {len(PROBES)-1} admitted mutations, "
          f"{len(cases)} caller cases, expected {total} engine runs, completed {completed}, complete")


if __name__ == "__main__":
    main()
