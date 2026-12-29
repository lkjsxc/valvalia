"""Cumulative checks. Each request and its full expected response are paired here."""
from controls import controls
import oracle
import threads
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def mutation_case():
    raw = (HERE/"fixtures/null.txt").read_text().strip()
    ops = oracle.operations(raw.split("|", 1)[1])
    return raw, oracle.report((("id",), 0), ops)


def mutation(engine, tmp):
    import shutil
    for source in HERE.glob("*.vva"):
        shutil.copy(source, tmp)
    mode = tmp/"mode.vva"
    valid = mode.read_text()
    predicate = "data[key] != MISSING"
    assert valid.count(predicate) == 1
    mode.write_text(valid.replace(predicate, "data[key] > 1"))
    raw, expected = mutation_case()
    wanted = (expected+"\n").encode()
    cmd = [V, "run", tmp/"main.vva", *FLAGS, "--engine", engine, *GRANTS]
    wrong = run(cmd, raw.encode())
    observed = wanted.replace(b'break {"id":null} value(id)', b'included')
    assert wrong == observed and wrong != wanted, (wrong, wanted)
    try:
        compare(engine, wrong, wanted, [(raw, expected)])
    except AssertionError:
        print("null mutation detected", engine, "expected", expected, "observed", wrong.decode().strip())
    else:
        raise AssertionError("wrong version escaped")


def history_case(command, base, changes):
    text = "#".join([base, *(x for x, _ in changes)])
    return f"{command} 0 a,b 100|{text}", oracle.history(("ab", 0), base, changes)


def cases(n):
    for line in (HERE / "fixtures/wire.txt").read_text().splitlines():
        yield line, canonical(json.loads(line.split("|")[1]))
    for raw in ["{}", ' { "a" : null ,\n "b": false }\t', '{"a":0}', '{"a":true}', '{"a":2}']:
        yield "wire 2 b,a|" + raw, canonical(json.loads(raw))
    # Offsets measured from the first byte after |, including whitespace.
    for raw, at in [
        ('', 0), ('[1]', 0), ('{"c":1}', 1), ('{"a":1,"a":0}', 7),
        ('{"a":3}', 5), ('{"b":01}', 6), ('{"a":-1}', 5), ('{"a":1.2}', 6),
        ('{"a":null,}', 10), ('{"a":falze}', 8), ('{"a":t', 6), ('{}x', 2),
        ('{"a\\n":0}', 3), ('{"a" 1}', 5), ('{"a":{}}', 5), ('{"a":12}', 6),
        ('{"":1}', 2), ('{"1":1}', 2), ('{"a":"x"}', 5), ('{', 1),
    ]:
        yield "wire 2 b,a|" + raw, f"error wire {at}"
    for keys in ["a,a", "a,b,c,d,e,f,g", "1", "ab,", "a-x", "a"*25]:
        yield f"wire 0 {keys}|{{}}", "error vocabulary"
    for m in ["16", "-1", "00", "+2"]:
        yield f"wire {m} a|{{}}", "error maximum"
    for bad in ["?", "x|{}"]:
        yield bad, "error header"
    if n >= 2:
        prefix = "versions 2 b,a|"
        yield (prefix + "z;- b?=bool a!=null/0..1;+;-;+|A;+;- a?=int;-;+ b!=true/false",
               "A;+;- a?112;-;+ b!12|z;- a!50 b?12;+;-;+")
        for value, reason in [
            ("x;-;-;-", "operation"), ("1x;-;-;-;-", "operation"),
            ("x;-;-;-;-|x;+;+;+;+", "repeat"),
            ("x;- a?=null a!=true;-;-;-", "repeat"),
            ("x;-;-;a;-", "flag"), ("x;- f?=true;-;-;-", "key"),
            ("x;- a!=;-;-;-", "kind"), ("x;- a!=1..0;-;-;-", "range"),
            ("x;- a!=0..3;-;-;-", "range"), ("x;+ a!=true/;-;-;-", "kind"),
            ("x;+ a=null;-;-;-", "field"),
            ("|".join(f"x{i};-;-;-;-" for i in range(9)), "operations"),
        ]:
            yield prefix + value, "error " + reason
    if n >= 3:
        for mode in "!?":
            for val in ["-", "null", "false", "0"]:
                msg = "{}" if val == "-" else '{"a":'+val+'}'
                why = "missing(a)" if val == "-" and mode == "!" else "ok"
                yield f"read 0 a|- a{mode}=null/bool/int|{msg}", f"a={val} {why}"
        yield ('read 2 f,e,d,c,b,a|- d!=null a!=int e?=true c!=null|{"b":0,"c":0,"f":0,"e":false}',
               "a=- b=0 c=0 d=- e=false f=0 missing(a),missing(d),value(c),value(e),forbidden(b),forbidden(f)")
        yield 'read 0 a|+|{"a":false}', "a=false ok"
        yield 'read 0 a|- a!=0|{"a":null}', "a=null value(a)"
    if n >= 4:
        prefix = "read 0 a,b,c|- a?=null b?=null c?=null "
        yield prefix + '>a,b >b,a|{"a":null}', "a=null b=- c=- need(a,b)"
        yield prefix + '>a,b >b,a|{"b":null,"a":null}', "a=null b=null c=- ok"
        yield prefix + '>c,b ~a,c >a,b|{"c":null,"a":0}', (
            "a=0 b=- c=null value(a),need(c,b),exclude(a,c),need(a,b)")
        for word, why in [(">a,a", "self"), (">a,d", "endpoint"), (">a", "rule"),
                          ("~a,b ~b,a", "repeat"), (">a,b >a,b", "repeat")]:
            yield prefix + word + "|{}", "error " + why
        yield "read 0 a,b|+ >a,b a!=null|{}", "error endpoint"
        yield "versions 0 a,b|f;+ >b,a a!=0 b?=null;-;-;-", "f;+ a!16 b?2 need(b,a);-;-;-"
    if n >= 5:
        for spec in ["-", "+", "- a!=bool/null", "+ b!=int a?=null",
                     "- a!=null b?=0 >a,b ~a,b", "- a!=true b?=null >a,b >b,a",
                     "- a?=true b?=null c!=0 ~a,c", "- c!=1..2 a!=false b?=bool"]:
            yield f"least 2 c,a,b 1000|{spec}", oracle.least(("abc", 2), spec)
        yield "least 0 a 6|- a!=0", "error budget"
        yield "least 0 a 7|- a!=0", '{"a":0}'
        yield "least 0 a 100001|-", "error limit"
    if n >= 6:
        for a, b in [("-", "- a!=0"), ("- a!=0", "- a?=0"), ("+", "-"),
                     ("- a!=null b?=0 >a,b ~a,b", "+"),
                     ("- b!=int c!=bool", "- a!=true b?=null >b,a"),
                     ("- a!=null/0", "- a!=0"), ("- b!=null a?=bool", "- b!=null"),
                     ("- a!=int b?=int c?=null", "- a!=2 b?=int c?=null ~a,c")]:
            yield f"compare 2 b,c,a 1000|{a}|{b}", oracle.direction(("abc", 2), a, b)
        yield "compare 0 a 1|-|-", "error budget"
    if n >= 7:
        yield mutation_case()
        for ops in [
            "post;-;+ a!=bool;-;+ a!=null",
            "z;- a!=null;-;- a!=0;-|get;- a?=null;-;- a!=null;-",
            "get;- a!=null b?=bool >a,b;+;- a!=null;+ b!=null",
        ]:
            yield "roll 0 a,b 100|" + ops, oracle.report(("ab", 0), oracle.operations(ops))
        yield "roll 0 a 1|get;-;-;-;-", "error budget"
    if n >= 8:
        catalogue = ["-", "+", "- a!=null", "+ a?=bool b!=0",
                     "- a?=null b?=bool >a,b", "- a!=0 b!=0 ~a,b"]
        for a in catalogue:
            for b in catalogue:
                yield f"both 0 a,b 100|{a}|{b}", oracle.direction(("ab", 0), a, b)
        for keys in ["abc", "abcd", "abcde", "abcdef"]:
            for a, b in [("+ a!=int", "- a!=2"), ("+ a?=null", "+ a!=0")]:
                yield ("both 2 " + ",".join(keys) + " 10000|" + a + "|" + b,
                       oracle.direction((keys, 2), a, b))
        yield "reduced 0 a 2|- a!=0|-", "error budget"
        yield "both 2 a,b 100|+ a!=null/int b?=true|+ a!=0..2", 'break {"a":null} value(a)'
    if n >= 9:
        plain = "- a?=null b?=bool"
        linked = plain + " >a,b"
        base = f"x;{plain};-;{linked};-|y;-;-;-;-"
        changes = [
            ("x;2;" + plain, None),
            ("x;2;" + linked, None),
            ("x;2;+|y;1;- a!=0..4", "range"),
            ("x;2;+|x;2;-", "repeat"),
            ("zz;0;+", "operation"),
            ("x;1;+|y;3;+ a?=bool", None),
            ("y;3;+ a?=true/false", None),
        ]
        yield history_case("edit", base, changes)
    if n >= 10:
        base = "get;- a!=null/0;-;- a!=0;-"
        for fault, why in [("ok", None), ("reverse", None), ("missing", "incomplete"),
                           ("repeat", "duplicate"), ("contents", "contents"), ("cache", "cache"),
                           *((k, "tag") for k in ["direction", "operation", "batch", "run", "revision"])]:
            yield (f"batch 0 a 100 {fault}|{base}",
                   "error " + why if why else oracle.history(("a", 0), base, []))
        yield "batch 0 a 1 ok|" + base, "error budget"
    if n >= 11:
        for spec in speed_cases():
            yield "roll 2 a,b 100000|" + spec, oracle.report(("ab", 2), oracle.operations(spec))
    yield "wire 0 a|{}" + " "*(8192-11), "{}"
    yield 'wire 2 _Z,q_1|{"q_1":2,"_Z":null}', '{"_Z":null,"q_1":2}'
    if n == 13:
        yield from threads.cases(HERE)
    yield "wire 0 a|{}" + " "*8192, "error size"


def speed_cases():
    return (HERE/"fixtures/speed.txt").read_text().splitlines()


def speed(engine, rust):
    import platform
    specs = speed_cases()
    reference = [oracle.report(("ab", 2), oracle.operations(x)) for x in specs]
    timings = {}
    counts = {}
    for label, cmd in [("rust", [rust, "speed"]),
                       (engine, [V, "run", HERE/"speed.vva", *FLAGS, "--engine", engine,
                                 "--grant", "out", "--grant", "clock"])]:
        rows = run(cmd).decode().splitlines()
        assert len(rows) == 2 * len(reference) > 0
        for i, row in enumerate(rows):
            elapsed, sets, tests, answers, witnesses, size, text = row.split(" ", 6)
            assert text == reference[i//2], row
            assert int(size) == len(text) and int(answers) == 4
            assert int(witnesses) == text.count(" break ")
            assert int(sets) > 0 and int(tests) > 0
            counters = (sets, tests, answers, witnesses, size)
            assert counts.setdefault(i, counters) == counters
            timings[label, i] = int(elapsed)
    print("host", platform.node(), platform.machine())
    for i, fields in counts.items():
        name = specs[i//2].split(";")[0]
        print(name, ("full", "reduced")[i%2], "sets combinations answers witnesses bytes",
              *fields, engine, timings[engine, i], "rust", timings["rust", i], "ns")
    print("timings expected=6 completed=6 verified=6 missing=0 complete")


def run(cmd, data=b"", timeout=45):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True,
                          cwd=ROOT, timeout=timeout).stdout


def compare(label, actual, expected, items):
    if actual == expected:
        return
    lines = actual.splitlines()
    for i, (raw, answer) in enumerate(items):
        got = lines[i] if i < len(lines) else None
        if got != answer.encode():
            raise AssertionError((label, i, raw[:240], answer, got))
    raise AssertionError((label, "extra bytes or missing terminator", actual[-60:]))


def check(engine, n, tmp, items):
    data = b"\x1e".join(x.encode() for x, _ in items)
    expected = "".join(y+"\n" for _, y in items).encode()
    (tmp/"expected").write_bytes(expected)
    run(["rustc", "-O", "--edition=2021", HERE/"witness.rs", "-o", tmp/"rust"])
    compare("rust", run([tmp/"rust"], data), expected, items)
    if n == 13:
        threads.verify(engine, V, FLAGS, GRANTS, HERE, tmp, items, run, compare)
    else:
        cmd = [V, "run", HERE/"main.vva", *FLAGS, "--engine", engine, *GRANTS]
        compare(engine, run(cmd, data), expected, items)
    if n >= 11:
        speed(engine, tmp/"rust")
    if n >= 12:
        controls(engine, tmp, V, FLAGS)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mutation", action="store_true")
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    a = parser.parse_args()
    items = list(cases(a.through))
    count = len(items)
    prefix = f"{a.engine} through {a.through} expected={count}"
    (ROOT/"target").mkdir(exist_ok=True)
    try:
        assert 0 < count <= 256
        with tempfile.TemporaryDirectory(dir=ROOT/"target") as tmp:
            check(a.engine, a.through, Path(tmp), items)
            if a.mutation:
                assert a.through >= 7
                mutation(a.engine, Path(tmp))
    except Exception as exc:
        print(prefix, "completed=0 verified=0 failed", exc, flush=True)
        raise
    print(prefix, f"completed={count} verified={count} missing=0 complete")


if __name__ == "__main__":
    main()
