"""Run from the repository root with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import shutil
from performance import check_speed
from scoped import check_scoped
from ownership import check_ownership
from oracle import answers, paired, exhaustive, OLD, batched, splits, NEW, FAILED

HERE = Path(__file__).resolve().parent
V = Path(os.environ["VALVALIA_COMPILER"])
COMMON = ["--no-store", "--library-dir", V.parent / "library"]
RUST = Path.home() / ".cargo/bin/rustc"


def deadlines():
    tie = (HERE / "fixtures/tie").read_text()
    yield tie, "m action go 1 1 5 timeout\nm action go 2 2 10 timeout\n"
    yield tie.replace("key 5", "key 4"), "m action top 1 2 4 exact\n"
    yield tie.replace("key 5", "key 6"), "m action go 1 1 5 timeout\nm action go 2 2 11 timeout\n"


def cases(stage):
    yield (HERE / "fixtures/scripts").read_text(), (
        "map old 10 1\nmap new 12 0\nkey 1 0 x\nkey 2 0 a\nend 5\n")
    yield "show parse\nmap a 1\nend 0", "map a 1 0\nend 0\n"
    for text, error in [
        ("", "1 1 missing-end"), ("map a 0", "1 3 wait"),
        ("map a -1", "1 3 time"), ("map a 1000000001", "1 3 time"),
        ("map a 1\nkey 5 a\nkey 4 a", "3 2 order"),
        ("map a 1\nkey 2 x\nend 1", "3 2 order"),
        ("map a 1\nkey 4 x\nmap b 3", "3 1 command"),
        ("map a 1\nmap a 2", "2 2 map-name"),
        ("map a 1\nmap b 2\nmap c 3", "3 1 maps"),
        ("map a 1\nend 1\nkey 2 x", "3 1 after-end"),
        ("map a 1\nkey 2 ?", "2 3 name"),
        ("map a 1\nend 1 x", "2 3 fields"),
        ("map a 1\nkey 2", "2 3 fields"),
        ("map " + "a"*25 + " 1", "1 2 name"),
        ("map a 1\nbind cmd" + " k"*17, "2 19 width"),
        ("map a 1\n" + "x"*1025, "2 1 line"),
        ("map a 1\nkey 1000000000 z", "3 1 missing-end"),
    ]:
        yield text, f"error {error}\n"

    if stage >= 2:
        yield ("show pairs\nmap m 1\nbind big z z | g x z\nbind short z | g\n"
               "bind mid g x\nmap n 1\nbind same g\nend 2"), (
            "pair m 4 short g | 5 mid g x\npair m 4 short g | 3 big g x z\n"
            "pair m 5 mid g x | 3 big g x z\npair m 4 short z | 3 big z z\n")
        for aliases, why in [("x | x", "2 5 duplicate"), ("x |", "2 5 empty"),
                             ("| x", "2 3 empty"), ("g | | x", "2 5 empty"),
                             ("x y | z\nbind bar x y", "3 3 duplicate")]:
            yield f"map m 5\nbind foo {aliases}\nend 0", f"error {why}\n"

    if stage >= 3:
        yield ("show lookup\nmap a 1\nbind delta x | g x z\nbind go g\n"
               "bind top g g\nmap b 2\nbind other g\nend 0"), (
            "node a 0 - + []\nnode a 4 go + [g]\nnode a 5 top . [g g]\n"
            "node a 0 - + [g x]\nnode a 3 delta . [g x z]\nnode a 3 delta . [x]\n"
            "node b 0 - + []\nnode b 7 other . [g]\n")

    if stage >= 4:
        yield ("map old 5\nbind go g\nbind top g g\nbind swap t | y\n"
               "key 0 a\nkey 1 g\nkey 2 g\nkey 2 y\nend 4"), (
            "old literal a 1 1 0 unbound\nold action top 2 3 2 exact\n"
            "old action swap 4 4 2 exact\n")
        yield "map empty 4\nend 1", ""

    if stage >= 5:
        yield ("map m 10\nbind one a\nbind long a b c\nbind pair b d\n"
               "key 0 a\nkey 2 b\nkey 6 d\nend 7"), (
            "m action one 1 1 6 mismatch\nm action pair 2 3 6 exact\n")
        yield ("map m 10\nbind long a b c\nbind bit b\n"
               "key 0 a\nkey 1 b\nkey 2 d\nend 3"), (
            "m literal a 1 1 2 mismatch\nm action bit 2 2 2 exact\nm literal d 3 3 2 unbound\n")
        yield ("map m 10\nbind one a\nbind two a b\nbind long a b c d\n"
               "key 1 a\nkey 2 b\nkey 3 c\nkey 4 x\nend 9"), (
            "m action two 1 2 4 mismatch\nm literal c 3 3 4 unbound\nm literal x 4 4 4 unbound\n")

    if stage >= 6:
        yield from deadlines()
        for t in range(0, 8):
            keys = [(0, 'a'), (1, 'b'), (t+1, 'a'), (t+2, 'z')]
            bindings = {tuple("aba"): "trio", tuple("ab"): "duo", tuple("az"): "other"}
            rows = answers(bindings, 5, keys, t+4)
            yield ("map m 5\nbind trio a b a\nbind duo a b\nbind other a z\n"
                   f"key 0 a\nkey 1 b\nkey {t+1} a\nkey {t+2} z\nend {t+4}"), (
                       "".join(r.render("m") for r in rows))
        yield "map m 5\nbind hi a b c\nkey 0 a\nkey 3 b\nend 4", (
            "m literal a 1 1 4 end\nm literal b 2 2 4 unbound\n")
        yield ("map m 5\nbind hi a b c\nkey 0 a\nkey 3 b\nkey 6 c\n"
               "key 9 a\nend 14"), "m action hi 1 3 6 exact\nm literal a 4 4 14 timeout\n"
        yield "map m 1\nbind hi a b\nkey 1 a\nend 1", "m literal a 1 1 1 end\n"

    if stage >= 7:
        yield paired([], 0)
        yield paired([(0, "g")], 1)
        yield paired([(0, "g")], 6, (OLD, ("new", 4, OLD[2])))
        yield paired([(0, "g"), (0, "g")], 4, (
            ("a", 3, {("g", "g"): "go"}), ("b", 3, {("g",): "go"})))
        yield paired([(0, "x"), (1, "g")], 4, (
            ("a", 2, {("g",): "g"}), ("b", 2, {})))
        yield from exhaustive()

    if stage >= 8:
        yield from splits()
        yield batched([(0, "x"), "pass", (1, "g"), "pass", 2, (4, "g")], 6)
        yield batched([(0, "g"), "pass", (1, "g"), "pass", (2, "g")], 4)
        yield "show batches\nmap a 1\nend 0", "error 3 1 two-maps\n"
        header = "show batches\nmap a 1\nmap b 1\n"
        yield header + "key 1 a\n" * 65 + "end 2", "error 69 1 batch\n"
        yield header + "pass\n" * 128 + "end 2", "error 132 1 passes\n"

    if stage >= 9:
        yield (HERE / "fixtures/advance").read_text(), (HERE / "fixtures/advance.out").read_text()
        # A time advance can release a whole series of keys on the slow
        # side. Waiting on both maps forbids reporting any of them early.
        slow = ("slow", 30, {tuple("abcde"): "all", ("a",): "one"})
        fast = ("fast", 1, {(letter,): letter for letter in "abcde"})
        events = [(0, "a"), "pass", (1, "b"), "pass", (2, "c"),
                  (3, "d"), "pass", "pass", 32, 33, 34]
        yield batched(events, 35, (slow, fast))
        yield batched(events, 35, (fast, slow))
        # A full range on one side straddles the comparison boundary.
        yield batched([(0, "g"), (1, "x"), "pass", 2, 3], 4, (OLD, NEW))
        yield batched(["pass", 0, "pass", 2, "pass"], 2)
        yield batched([(0, "a"), (2, "b"), "pass", 6, 7, "pass", 9], 10, FAILED)
        yield batched([(0, "g"), 2, (2, "g"), "pass", 4], 4)
        yield batched([(0, "x"), 1, (1, "g"), 2, "pass", 3], 5)
        yield batched([(0, "g"), "pass", 1, (1, "x"), 2, 3], 3)
        yield "show batches\nmap a 1\nmap b 2\nadvance 3\nkey 2 x\nend 4", "error 5 2 order\n"

    if stage >= 10:
        # The cancelled and restarted scripts use the same maps, key
        # numbers, times and first pass, differing only in script ID.
        yield batched([(0, "a"), (1, "b"), "pass"], None, FAILED, audit=True)
        yield batched([(0, "a"), (1, "b"), "pass", (2, "d"), "pass", 8],
                      10, FAILED, audit=True, stale=True)
        yield batched([(0, "a"), "pass", (1, "b")], None, FAILED, audit=True)
        yield batched([(0, "a"), "pass", (1, "b"), 6, "pass", 8],
                      10, FAILED, audit=True, stale=True)
        yield batched([(0, "x"), (1, "g"), "pass", (1, "x"), 3, "pass"],
                      3, audit=True)
        yield batched([], 0, audit=True)
        yield "show delivery\nmap a 1\nmap b 2\ncancel", "error 4 1 no-pass\n"
        yield ("show delivery\nmap a 1\nmap b 2\nkey 0 a\ncancel\nend 0",
               "error 6 1 after-end\n")

    if stage >= 11:
        # A full-width path fills the scan's fixed key ID array exactly.
        full = " ".join("abcdefghijklmnop")
        expected = "".join(f"node m 0 - + [{' '.join('abcdefghijklmnop'[:i])}]\n"
                           for i in range(16))
        yield (f"show lookup\nmap m 5\nbind leaf {full}\nend 0",
               expected + f"node m 3 leaf . [{full}]\n")


def run(cmd, timeout=360):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=timeout, check=True)
    return result.stdout.decode()


def compare(label, data, expected, got):
    if got == expected:
        return
    parts = got.split(".\n")
    for i, (script, answer) in enumerate(data):
        if i >= len(parts) or parts[i] != answer:
            raise AssertionError((label, i, script, answer, parts[i:i+1]))
    raise AssertionError((label, "extra output", got[-100:]))


def check(engine, stage, root):
    data = [(text, expected.replace("@id", str(i)))
            for i, (text, expected) in enumerate(cases(stage), 1)]
    scripts = root / "scripts"
    scripts.write_text("\n.\n".join(text.rstrip("\n") for text, _ in data))
    expected = "".join(out + ".\n" for _, out in data)
    rust = root / "witness"
    run([RUST, "--edition=2024", "-O", HERE / "witness.rs", "-o", rust])
    compare("Rust", data, expected, run([rust, scripts]))
    cmd = [V, "run", HERE / "main.vva", *COMMON, "--engine", engine,
           "--grant", f"source={root}", "--grant", "out"]
    compare(engine, data, expected, run(cmd))
    if stage >= 6:
        scratch = root / "wrong"
        scratch.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copyfile(path, scratch / path.name)
        order = scratch / "clock.vva"
        original = order.read_text()
        needle = "expiry == now && Event::Timeout < event"
        assert original.count(needle) == 1
        order.write_text(original.replace(needle, "expiry == now && event == Event::End"))
        tie, control, _ = deadlines()
        scripts.write_text(tie[0].strip() + "\n.\n" + control[0])
        wrong = run([*cmd[:2], scratch / "main.vva", *cmd[3:]])
        assert wrong == "m action top 1 2 5 exact\n.\n" + control[1] + ".\n", wrong
        try:
            compare("mutant", [tie, control], tie[1] + ".\n" + control[1] + ".\n", wrong)
        except AssertionError as ex:
            assert ex.args[0][1] == 0
            print(engine, "rejected key-first mutant", repr(wrong), "expected", repr(tie[1]))
        else:
            raise AssertionError("accepted key before timeout")
    if stage >= 11:
        check_speed(root, rust, cmd, run, engine)
    if stage >= 12:
        check_ownership(root, V, COMMON, engine, RUST, run)
    if stage >= 13:
        check_scoped(root, V, COMMON, engine, rust, run, compare)
    print(f"PASS through {stage} {engine} + Rust, {len(data)} scripts, {len(expected)} bytes, complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as work:
        check(args.engine, args.through, Path(work).resolve())
