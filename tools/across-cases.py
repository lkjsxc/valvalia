"""Generate finite family cases for valvalia test."""

import argparse
from collections import Counter
from itertools import product
from pathlib import Path

COLUMN = """\
const fn cell(n: usize, w: usize) -> usize {
    if w == 0 { n % 3 } else { n / 3 % 3 }
}
"""
TAGS = COLUMN + """\
const fn site(n: usize) -> type across w in 0..2 if cell(n, w) < 2 { cell(n, w) }
struct Tag<P> { value: usize }
"""
NUMBERS = COLUMN + """\
const fn common(n: usize) -> usize across w in 0..2 if cell(n, w) < 2 { cell(n, w) }
"""
CHOICES = """\
const fn pick(domain: usize, table: usize) -> usize across w in 0..2
    if domain & (1usize << w) != 0 choose i in 0..2 {
    table & (1usize << (2 * w + i)) != 0
}
"""
EMPTY = "reject E_WORLD_EMPTY"
DIFFER = "reject E_WORLD"
NO_CHOICE = "reject E_WORLD_CHOICE"


def cases():
    # None denotes an excluded world. Each pair of digits is a column.
    columns = [(a, b) for b, a in product((0, 1, None), repeat=2)]
    for i, left in enumerate(columns):
        present = set(left) - {None}
        expected = EMPTY if not present else DIFFER
        if len(present) == 1:
            expected = f"value {next(iter(present))}"
        body = f"pub fn probe() -> usize {{ common({i}) }}\n"
        yield f"consensus_{i}", expected, NUMBERS + body

        for j, right in enumerate(columns):
            # Distinct arguments even on the diagonal. Equality must come
            # from the evaluated columns, not an identical application.
            expected = "value 42" if left == right else DIFFER
            if not present or right == (None, None):
                expected = EMPTY
            body = f"""\
fn read(x: Tag<site({i})>) -> usize {{ x.value }}
pub fn probe() -> usize {{
    let y: Tag<site({9 + j})> = Tag {{ value: 42 }};
    read(y)
}}
"""
            yield f"identity_{i}_{j}", expected, TAGS + body

    # Enumerate all subsets of candidates per world independently of the
    # compiler's scan. Intersect first, then select the smallest survivor.
    subsets = [set(), {0}, {1}, {0, 1}]
    for domain, active in enumerate(subsets):
        for first, second in product(range(4), repeat=2):
            allowed = [subsets[first], subsets[second]]
            common = {0, 1}.intersection(*(allowed[w] for w in active))
            expected = f"value {min(common)}" if common else NO_CHOICE
            if not active:
                expected = EMPTY
            table = first + 4 * second
            body = f"pub fn probe() -> usize {{ pick({domain}, {table}) }}\n"
            yield f"choice_{domain}_{table}", expected, CHOICES + body


def boards(n, allowed, a, b):
    # Work on literal strings. Never invoke a predicate from the test program.
    for letters in product(".X", repeat=n):
        row = "".join(letters)
        if row.count("X") in allowed:
            for i, j in product(range(n + 1 - len(a)), range(n + 1 - len(b))):
                if row.startswith(a, i) and row.startswith(b, j):
                    yield row, i, j, tuple(range(i, i + len(a))) + tuple(range(j, j + len(b)))


def load(name):
    path = Path(__file__).resolve().parents[1] / name
    return path.read_text(encoding="utf-8").removeprefix("// expect: value 42\n")


def change(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f"expected {count} occurrences of {old!r}")
    return text.replace(old, new)


def jig():
    program = load("tests/conformance/across/jig.vva")
    for n in (2, 3):
        observed = list(boards(6, range(n + 1), "X.X", ".X.X"))
        assert len(observed) == {2: 3, 3: 12}[n]
        assert {3 * a + b for _, a, b, _ in observed} == ({3, 7, 11} if n == 2 else {1, 3, 5, 7, 9, 11})
        for a, b in product(range(7), repeat=2):
            same = all(pos[a] == pos[b] for _, _, _, pos in observed)
            source = change(program, "fits(w, 2)", f"fits(w, {n})")
            source = change(source, "Plug<slot(1)>", f"Plug<slot({a})>")
            source = change(source, "Socket<slot(5)>", f"Socket<slot({b})>")
            yield f"jig{n}_{a}_{b}", "value 42" if same else DIFFER, source


def clocks():
    program = load("examples/synchronise.vva").split("#[test]", 1)[0]
    program = change(program, "fn reading()", "pub fn probe()")
    volts = [10, 10, 12, 13, 13, 13, 14, 14, 14]
    amps = [1, 2, 2, 3]
    # Place each flash first, then read off both sample times.
    times = []
    for flash in range(12):
        start_v = flash - 4
        start_i = flash - 2
        if start_v in range(6) and start_i in range(6):
            times.append((list(range(start_v, start_v + 9)), list(range(start_i, start_i + 8, 2))))
    assert len(times) == 4
    for i, j in product(range(len(volts)), range(len(amps))):
        same = all(v[i] == a[j] for v, a in times)
        source = change(program, "voltage::<8>", f"voltage::<{i}>")
        source = change(source, "current::<3>", f"current::<{j}>")
        yield f"clocks_{i}_{j}", f"value {volts[i] * amps[j]}" if same else DIFFER, source


def album():
    program = load("tests/conformance/across/album.vva")
    # A spare is removable exactly when its slot occurs at least twice.
    observed = list(boards(4, {1}, "..", ".X."))
    assert len(observed) == 2
    for mask in range(4):
        selected = [pos for _, _, b, pos in observed if mask & (1 << b)]
        assert all(set(row) == set(range(4)) for row in selected)
        choices = [k for k in range(5) if all(row.count(row[k]) >= 2 for row in selected)]
        for item in [None, *range(5)]:
            possible = [k for k in choices if item is None or item == k]
            source = program
            if mask == 3:
                source = change(source, "book.with_right_margin()", "book")
            else:
                # Vary the observation, keeping the same sale method.
                source = change(source, "Book<2>", f"Book<{mask}>", 2)
                source = change(source, "Book::<2>", f"Book::<{mask}>")
            if item is not None:
                source = change(source, "coverage(w, i) == 4", f"i == {item} && coverage(w, i) == 4")
            if not selected:
                expected = EMPTY
            elif not possible:
                expected = NO_CHOICE
            else:
                serials = list(range(10, 15))
                sold = serials.pop(possible[0])
                source = change(source, "sold == 11", f"sold == {sold}")
                for i, (old, new) in enumerate(zip([10, 12, 13, 14], serials)):
                    source = change(source, f"kept[{i}] == {old}", f"kept[{i}] == {new}")
                expected = "value 42"
            label = "any" if item is None else str(item)
            yield f"album_{mask}_{label}", expected, source


def programs():
    yield from jig()
    yield from clocks()
    yield from album()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="fresh directory to create")
    parser.add_argument("--programs", action="store_true", help="vary the jig, clocks and album programs")
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True)
    counts = Counter()
    for name, expected, source in (programs() if args.programs else cases()):
        with (directory / f"{name}.vva").open("x", encoding="utf-8") as output:
            output.write(f"// expect: {expected}\n{source}")
        counts[expected] += 1
    if sum(counts.values()) != (158 if args.programs else 154):
        raise ValueError("incomplete enumeration")
    print(sum(counts.values()), "cases", dict(sorted(counts.items())))


if __name__ == "__main__":
    main()
