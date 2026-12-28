"""Read the generated call sites and the two runs without trusting the search loop."""

from dataclasses import dataclass
from itertools import product
import re


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def bindings(ir, requests, *, typed=False):
    """Narrow audit of the generated wrappers in ordinary admitted, unoptimized IR."""
    require(ir.startswith("valvalia-ir 1\n"), "unexpected IR")
    functions = re.findall(r'^fn "([^"]+)" ([^\n]+)\n(.*?)^endfn$', ir, re.M | re.S)
    names = [name for name, _, _ in functions]

    def body(name):
        require(names.count(name) == 1, f"missing or ambiguous function {name}")
        return functions[names.index(name)][2]

    def calls(name):
        return [line.split() for line in body(name).splitlines() if re.match(r"^@\S+ call ", line)]

    def target(call):
        return names[int(call[3])]

    def site(call):
        return f"f{call[3]}{call[0]}"

    dispatch = calls("pairs" if typed else "compare")
    require(list(map(target, dispatch)) == [r.name for r in requests], "comparison dispatch changed")
    roots = [("replay", "sample", 1), ("sample", "compare", 1)]
    if typed:
        roots += [("main", "sample", 1), ("compare", "parse_choices", 1),
                  ("compare", "pairs", 1), ("$start:original", "$start:decode", 1)]
    else:
        roots += [("main", "search", len(requests)), ("search", "sample", 1)]
    sites = []
    for caller, callee, count in roots:
        matches = [c for c in calls(caller) if target(c) == callee]
        require(len(matches) == count, f"{caller} lost {callee}")
        if typed:
            sites.append(f"{caller} -> {callee} {site(matches[0])}")
    if typed:
        for module, eof in [("explicit", 0), ("implicit", 1)]:
            name = f"{module}::observe"
            chain = calls(name)
            require(len(chain) == 1 and target(chain[0]) == "drive", f"{name} wrong driver body")
            call = chain[0]
            require(len(call) == 7 and f" read {call[4]} move 0\n" in body(name)
                    and f" read {call[5]} copy 1\n" in body(name)
                    and f" int {call[6]} {eof}\n" in body(name), f"{name} wrong driver arguments")
            sites.append(f"f{names.index(name)} {name} -> drive {site(call)} close_line={eof}")
    for request, branch in zip(requests, dispatch, strict=True):
        name = request.name
        code = body(name)
        require(re.match(r"authority @\S+\n", code), f"{name} missing empty authority")
        chain = [c for c in calls(name) if not target(c).startswith("$std::")]
        require(len(chain) == 6, f"{name} expected two start/join/driver chains")
        for offset, endpoint in [(0, request.left), (3, request.right)]:
            start, join, driver = chain[offset:offset + 3]
            require(target(start) == f"$start:{endpoint}" and target(join).startswith("$join:")
                    and target(driver) == request.driver, f"{name} wrong start, join or driver")
            require(join[5:] == [start[2]] and driver[4] == join[2]
                    and len(driver[5:]) == 1 + request.cleanup, f"{name} wrong turn argument")
            require(f" read {driver[5]} copy 0\n" in code, f"{name} wrong choice slice")
        sites.append(f"{name} {site(branch)} " + " ".join(map(site, chain)))
    return sites


@dataclass(frozen=True)
class Row:
    word: str
    left: tuple[str, str] | None
    right: tuple[str, str] | None

    def ready(self):
        return self.left is not None and self.right is not None


@dataclass(frozen=True)
class Result:
    verdict: str
    total: int
    pending: int
    frontier_pending: int
    selected: Row


def read_answer(stream):
    header = stream.readline()
    if header == b"?\n":
        return None
    sizes = re.fullmatch(rb"([0-9]+) ([0-9]+)\n", header)
    require(sizes, f"bad answer header {header!r}")
    value, log = map(int, sizes.groups())
    payload = stream.read(value + log)
    require(len(payload) == value + log, "incomplete answer")
    return payload[:value].decode(), payload[value:].decode()


def read_row(stream, index, word):
    require(stream.readline() == f"{index} {word}\n".encode(),
            f"missing or out of order comparison {index} word {word!r}")
    return Row(word, read_answer(stream), read_answer(stream))


def reduce_search(stream, requests, check_row=None):
    results = []
    for i, request in enumerate(requests):
        total = pending = frontier_pending = 0
        unresolved = None
        for length in range(request.depth + 1):
            for letters in product(request.replies, repeat=length):
                row = read_row(stream, i, "".join(letters))
                if check_row is not None:
                    check_row(request, row)
                total += 1
                if not row.ready():
                    pending += 1
                    frontier_pending += length == request.depth
                    if length == request.depth or row.left != row.right:
                        unresolved = row
                elif row.left != row.right:
                    break
            else:
                continue
            break
        if row.ready() and row.left != row.right:
            verdict = "refused"
        elif unresolved is not None:
            verdict = "unknown"
            row = unresolved
        else:
            verdict = "accepted"
        results.append(Result(verdict, total, pending, frontier_pending, row))
    require(not stream.read(1), "unexpected search suffix")
    return results


def check_replay(stream, results):
    for index, result in enumerate(results):
        row = result.selected
        require(read_row(stream, index, row.word) == row, f"replay mismatch at {index} {row.word!r}")
    require(not stream.read(1), "unexpected replay suffix")
