"""Independent complete-assignment oracle. No search stack or incremental bounds."""
import itertools


def assignments(book):
    names = sorted({k for k, _ in book})
    versions = [[0] + sorted(v for k, v in book if k == name) for name in names]
    for values in itertools.product(*versions):
        yield {k: v for k, v in zip(names, values) if v}


def valid(book, roots, lock):
    reachable = set()
    work = list(roots)
    while work:
        name, lo, hi = work.pop()
        version = lock.get(name, 0)
        if not lo <= version <= hi or (name, version) not in book:
            return False
        if name not in reachable:
            reachable.add(name)
            work.extend(book[name, version])
    return reachable == set(lock)


def cost(old, lock):
    return sum(old[n] != lock.get(n) for n in old), len(lock.keys() - old.keys())


def best(book, roots, old):
    names = sorted({k for k, _ in book})
    def rank(lock):
        return (*cost(old, lock), *(-lock.get(k, 0) for k in names))
    return min((x for x in assignments(book) if valid(book, roots, x)), key=rank, default=None)


def pairs(lock):
    return "".join(f" {k} {lock[k]}" for k in sorted(lock))


def edges(needs):
    return "".join(f" {n} {a} {b}" for n, a, b in needs)


def catalogue(book):
    return "".join(f"release {n} {v}{edges(rs)}\n" for (n, v), rs in book.items())


def result(name, old, lock):
    out = f"project {name}\n"
    if lock is None:
        return out + "impossible\n"
    changes, added = cost(old, lock)
    out += f"lock{pairs(lock)}\nchanges {changes} added {added}\n"
    for k in sorted(old.keys() | lock.keys()):
        if old.get(k) != lock.get(k):
            out += f"delta {k} {old.get(k, 0)} {lock.get(k, 0)}\n"
    return out


def exhaustive():
    for graph in ("chain", "shared", "cycle"):
        book = {}
        for v in (1, 2):
            book["a", v] = [("c" if graph == "shared" else "b", v, v)]
            book["b", v] = [("c", 1, v)]
            book["c", v] = [("a", 1, 2)] if graph == "cycle" else []
        for lo, hi in [(1, 2), (1, 1), (2, 2)]:
            roots = [("a", lo, hi)]
            if graph == "shared":
                roots.append(("b", 1, 2))
            for reverse in (False, True):
                rows = dict(reversed(list(book.items()))) if reverse else book
                for replay in (False, True):
                    data = "update\n" + catalogue(rows)
                    expected = ""
                    for i, old in enumerate(assignments(book)):
                        name = f"p{i}"
                        lock = best(book, roots, old)
                        if replay:
                            old = lock
                            lock = best(book, roots, old)
                            assert cost(old, lock) == (0, 0)
                        data += f"project {name}{edges(roots)}\nold{pairs(old)}\n"
                        expected += result(name, old, lock)
                    yield f"{graph}-{lo}-{hi}-{reverse}-{replay}", data + ".\n", expected + ".\n"
