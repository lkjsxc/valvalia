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
                    seen = set()
                    for i, old in enumerate(assignments(book)):
                        name = f"p{i}"
                        lock = best(book, roots, old)
                        if replay:
                            # Several histories can land on exactly the same
                            # lock. Replay each distinct winner once per input.
                            key = tuple(sorted(lock.items()))
                            if key in seen:
                                continue
                            seen.add(key)
                            old = lock
                            lock = best(book, roots, old)
                            assert cost(old, lock) == (0, 0)
                        data += f"project {name}{edges(roots)}\nold{pairs(old)}\n"
                        expected += result(name, old, lock)
                    yield f"{graph}-{lo}-{hi}-{reverse}-{replay}", data + ".\n", expected + ".\n"


def explanation(book, roots, lock, target):
    # Breadth-first layers give the shortest path. Keep only the first
    # (lexicographically earliest) prefix reaching each name.
    def children(path):
        needs = book[path[-1], lock[path[-1]]] if path else roots
        return sorted({n for n, _, _ in needs})
    queue = [()]
    seen = set()
    winner = None
    for prefix in queue:
        for child in children(prefix):
            if child not in seen:
                seen.add(child)
                queue.append(prefix + (child,))
                if child == target:
                    winner = queue[-1]
    stack = [()]
    loops = set()
    visits = 0
    while stack:
        path = stack.pop()
        for child in children(path):
            visits += 1
            if visits > 512:
                return "limit paths\n"
            if child in path:
                loops.add(child)
            else:
                stack.append(path + (child,))
    line = f"why {target}"
    if winner is None:
        line += " absent"
    else:
        incoming = roots
        for name in winner:
            line += "".join(f" [{a},{b}]" for n, a, b in sorted(incoming) if n == name)
            line += f" {name}@{lock[name]}"
            incoming = book[name, lock[name]]
    return line + "\n" + " ".join(["loops", *sorted(loops)]) + "\n"


def paths():
    for names in ("abcd", "abcdefg"):
        book = {(k, 1): [(n, 1, 2) for n in names if k != n] for k in names}
        roots = [(names[-1], 1, 1), ("a", 1, 1), ("d", 1, 1)]
        lock = best(book, roots, {})
        data = "update\n" + catalogue(book) + f"project demo{edges(roots)}\nwhy c\n.\n"
        expected = result("demo", {}, lock) + explanation(book, roots, lock, "c") + ".\n"
        yield "dense-" + names, data, expected


def report(book, projects, cancelled=()):
    counts = {}
    expected = ""
    for name, roots, old, target in projects:
        if name in cancelled:
            expected += f"project {name}\ncancelled\n"
            continue
        lock = best(book, roots, old)
        expected += result(name, old, lock)
        if lock is not None:
            if target:
                expected += explanation(book, roots, lock, target)
            for package in sorted(lock):
                expected += f"uses {name} {package}\n"
                counts[package] = counts.get(package, 0) + 1
    return expected + "".join(f"count {k} {counts[k]}\n" for k in sorted(counts))


def batch(command, book, projects):
    data = command + "\n" + catalogue(book)
    for name, roots, old, target in projects:
        data += f"project {name}{edges(roots)}\nold{pairs(old)}\n"
        if target:
            data += f"why {target}\n"
    return data + ".\n"


def mixed():
    book = {("app", 1): [("lib", 1, 2)] * 2, ("lib", 1): [], ("lib", 2): []}
    projects = [(name, [("app", 1, 1), ("lib", i, i)], {}, "lib")
                for i, name in enumerate(["app", "lib", "bad"], 1)]
    projects.append(("none", [], {}, "lib"))
    return book, projects


def rehearsal():
    book = {("a", 1): [], ("a", 2): [("gone", 1, 2)]}
    projects = [("fallback", [("a", 1, 2)], {"a": 2}, ""), ("empty", [], {}, "")]
    return book, projects


def speed(requests):
    book = {}
    for v in (1, 2):
        book["a", v] = [("b", 1, 2)]
        for left, right in zip("bcdefg", "cdefgh"):
            book[left, v] = [(right, v, v)]
        book["h", v] = [("a", 1, 3 - v)]
    projects = [("clean", [("a", 1, 2)], {}),
                ("stable", [("a", 1, 2)], dict.fromkeys("abcdefgh", 1)),
                ("pin", [("a", 2, 2), ("b", 1, 1)], {}),
                ("conflict", [("a", 2, 2), ("b", 2, 2)], {})]
    # Two unrestricted searches try both a versions and both seven-name
    # chains for each a. Each pinned search tries one whole chain.
    trials = 2 * (2 + 4 * 7) + 2 * 8
    reads = len(book) * (1 if requests else len(projects))
    size = reads * 48 + requests * 64
    text = f"trials {trials} backtracks {trials} requests {requests} reads {reads} bytes {size}\n"
    for name, roots, old in projects:
        text += result(name, old, best(book, roots, old))
    return text + ".\n"
