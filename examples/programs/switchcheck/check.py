"""Check a complete Switch Check transcript from standard input."""

import sys
from itertools import combinations_with_replacement, product, zip_longest
from pathlib import Path


def replies(word, quote_gap, buy_gap):
    # Everything before the first buy is a quote locked at request zero.
    quotes, buy, rest = word.partition("B")
    locked = 9 if quote_gap == 0 else 7
    prices = [locked] * len(quotes)
    if buy:
        charge = 7 if len(quotes) < buy_gap else (locked if quotes else 9)
        prices.append(charge)
    return prices + [0] * len(rest)


def expected():
    for order, count in [("buy-first", 0), ("quote-first", 23)]:
        cases = 0
        failures = []
        for size in range(5):
            for letters in product("QB", repeat=size):
                word = "".join(letters)
                for a, b in combinations_with_replacement(range(size + 1), 2):
                    quote, buy = (a, b) if order == "quote-first" else (b, a)
                    live = replies(word, quote, buy)
                    possible = [replies(word, g, g) for g in range(a, b + 1)]
                    record = f'"{word}" {a} {b} {live}'
                    matches = live in possible
                    if not matches:
                        failures.append(record)
                    verdict = "ok" if matches else "fail"
                    yield f"case {order} {record} {verdict}"
                    cases += 1
        if (cases, len(failures)) != (351, count):
            sys.exit(f"oracle error for {order}: {cases} cases, {len(failures)} failures")
        yield f"summary {order} {cases} {count}"
        yield f"shortest {order} {failures[0] if failures else 'none'}"


def main():
    model = list(expected())
    actual = sys.stdin.read().splitlines()
    for fixture in Path(__file__).with_name("fixtures.txt").read_text().splitlines():
        if fixture not in model:
            sys.exit(f"oracle disagrees with fixture: {fixture}")
        if fixture not in actual:
            sys.exit(f"missing fixture: {fixture}")
    for line, (want, got) in enumerate(zip_longest(model, actual), 1):
        if want != got:
            sys.exit(f"line {line}: expected {want!r}, got {got!r}")
    for row in actual:
        if row.startswith(("summary ", "shortest ")):
            print(row)
    print("complete: 702/702 cases checked")


if __name__ == "__main__":
    main()
