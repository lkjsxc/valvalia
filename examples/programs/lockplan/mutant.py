"""Negative control for counting changes only at roots. Work on private copies."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile
from check import FIX, HERE, ROOT, compare, execute
from oracle import best, result, valid


def mutation(engine, work):
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    data = (FIX / "04.in").read_text().split("project unchanged")[0] + ".\n"
    book = {}
    for v in (1, 2):
        book["app", v] = [("codec", 1, 2)]
        book["codec", v] = [("io", v, v)]
        book["io", v] = []
    old = {"app": 1, "codec": 1, "io": 1}
    all_two = dict.fromkeys(old, 2)
    roots = [("app", 2, 2)]
    forced = roots + [("codec", 2, 2)]
    winner = best(book, roots, old)
    assert winner == dict(old, app=2) and best(book, forced, old) == all_two
    assert valid(book, roots, all_two) and valid(book, roots, winner)
    tail = result("forced", old, all_two) + ".\n"
    expected = result("upgrade", old, winner) + tail
    wrong = result("upgrade", old, all_two) + tail
    for src in HERE.glob("*.vva"):
        shutil.copy(src, work)
    command = [compiler, "run", work / "main.vva", "--engine", engine, "--no-store",
               "--library-dir", compiler.parent / "library", "--grant", "input", "--grant", "out"]
    compare("original", execute(command, data), expected)
    search = work / "search.vva"
    text = search.read_text()
    # Ignore only version changes and removals of old non-root names in
    # candidate scoring. Keep addition counts and change reporting intact.
    for before, after in [
        ("    old: Lock,", "    roots: [bool; NAMES],\n    old: Lock,"),
        ("            old,", "            roots: [false; NAMES],\n            old,"),
        ("search.apply(roots);", "for r in roots { search.roots[r.id] = true; }\n        search.apply(roots);"),
        ("let score = cost(&self.old, &self.chosen, &list.order);", """let mut score = cost(&self.old, &self.chosen, &list.order);
                    for &id in &list.order {
                        if !self.roots[id] && self.old[id] != 0 && self.old[id] != self.chosen[id] {
                            score.changes -= 1;
                        }
                    }"""),
    ]:
        assert text.count(before) == 1, before
        text = text.replace(before, after)
    search.write_text(text)
    observed = execute(command, data)
    compare("wrong lock and unchanged forced control", observed, wrong)
    try:
        compare("mutant", observed, expected)
    except AssertionError as exc:
        print(f"complete {engine} original matched, root-only change rejected, forced control matched")
        print(exc)
        return
    raise AssertionError("unchanged oracle admitted the mutant")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        mutation(args.engine, Path(tmp))
