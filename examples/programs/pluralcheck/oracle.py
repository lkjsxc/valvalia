"""Text-level oracle. Template offsets are zero-based and half-open."""
import re


def lexical(source, translation):
    lines = []
    labels = {"$$": "dollar", "[": "open", "]": "close", "|": "bar"}
    for locale, text in [("source", source), ("fr", translation)]:
        for m in re.finditer(r"\$\$|\$[a-zA-Z]+|[^$\[\]|]+|.", text):
            token = m[0]
            if token == "$":
                return f"error {locale} 1 {m.start()+3} dollar\n"
            label = labels.get(token, "name" if token.startswith("$") else "text")
            value = " " + token[1:] if label == "name" else ""
            lines.append(f"{locale} K {label} {m.start()}..{m.end()}{value}\n")
    return "".join(lines)


def shared(stage):
    if stage >= 2:
        for a, b in [("x$FILEfoo9$$!$Z", "$b$b"), ("", "$$$a"), ("[=61|$a|]", "$$"),
                     ("$a $", ""), ("$a", "x$7"), ("$|", "$$"), ("$a$$_$abc", "a b")]:
            yield "tokens 0", a, b, lexical(a, b)


    if stage >= 6:
        for a, b, m in ranges():
            yield f"check {m}", a, b, "fr K " + report(a, b, exact_or_scan(a, b, m))


def evaluate(text, n):
    """Find the matching separators anew for each selected expression."""
    from collections import Counter
    path, names = [], []
    visits = 0

    def arm(lo, hi):
        nonlocal visits
        i = lo
        while i < hi:
            visits += 1
            if text[i] == "[":
                depth, bars = 0, []
                for j in range(i + 1, hi):
                    if text[j] == "]" and depth == 0:
                        break
                    if text[j] == "|" and depth == 0:
                        bars.append(j)
                    depth += (text[j] == "[") - (text[j] == "]")
                first, second = bars
                test, value = text[i+1:first].split("=")
                yes = (n % int(test[1:]) if test else n) == int(value)
                path.append(f"{i}..{j+1}{'Y' if yes else 'N'}")
                arm(first+1, second) if yes else arm(second+1, j)
                i = j + 1
            elif text.startswith("$$", i):
                i += 2
            elif text[i] == "$":
                j = i + 1
                while j < hi and text[j].isalpha():
                    j += 1
                names.append(text[i+1:j])
                i = j
            else:
                i += 1
                while i < hi and text[i] not in "[$":
                    i += 1

    arm(0, len(text))
    return path, names, Counter(names), visits


def evidence(a, b, n):
    left, right = evaluate(a, n), evaluate(b, n)
    x, y = left[2], right[2]
    result = [f"{'pass' if x == y else 'fail'} {n}"]
    for who, (path, names, counts, _) in [("source", left), ("translation", right)]:
        result.append(" ".join([who, "path", *path]))
        result.append(" ".join([who, "names", *names]))
        result.append(" ".join([who, "freq", *(f"{k}={v}" for k, v in sorted(counts.items()))]))
    for k in sorted(x.keys() | y.keys()):
        if x[k] != y[k]:
            result.append(f"{'missing' if x[k] > y[k] else 'extra'} {k} {abs(x[k]-y[k])}")
    return "\n".join(result) + "\n"


def report(a, b, points):
    failures = [n for n in points if evaluate(a, n)[2] != evaluate(b, n)[2]]
    return evidence(a, b, min(failures)) if failures else "pass\n"


def matrix(mode):
    from itertools import product
    tests = ("=0", "=1", "%2=0", "%3=1")
    arms = ("", "$a", "$a$a")
    templates = [f"[{t}|{x}|{y}]" for t, x, y in product(tests, arms, arms)]
    pairs = list(product(templates, repeat=2))
    assert len(pairs) == 1296
    keys = [f"K{chr(65+i//26)}{chr(65+i%26)}" for i in range(36)]
    body = "".join(f"{key}\t{text}\n" for key, text in zip(keys, templates))
    values = {t: [evaluate(t, n)[2] for n in range(66)] for t in templates}
    expected = []
    for i, (a, b) in enumerate(pairs):
        failures = [n for n in range(66) if values[a][n] != values[b][n]]
        witness = min(failures) if failures else "pass"
        expected.append(f"{keys[i//36]} {keys[i%36]} {witness}\n")
    yield f"{mode} 65\n@\n{body}@fr\n{body}.\n", "".join(expected)


def representatives(a, b, maximum):
    exact = {int(x) for x in re.findall(r"\[=(\d+)\|", a+b) if int(x) <= maximum}
    base = set()
    for r in range(60):
        for n in range(r, maximum+1, 60):
            if n not in exact:
                base.add(n)
                break
    return sorted(exact | base)


def ranges():
    yield "$file", "[=61|$item|$file]", 60
    yield "$file", "[=61|$item|$file]", 120
    yield "[=0|$zero|$n]", "$n", 0
    yield "[=1000000000|$file|$n]", "$n", 10**9
    yield "[=0|$a|[=60|$a|[=120|$a|$b]]]", "$a", 10**9
    yield "[=61|[=61|$file|$x]|$n]", "[=61|$file|$n]", 10**9
    yield "[%5=2|[=62|$z|$q]|$a]", "[%5=2|$q|$a]", 127
    yield "[%4=2|$x|$y]", "[%6=2|$x|$y]", 90


def exact_or_scan(a, b, maximum):
    if maximum < 4096:
        return range(maximum + 1)
    assert "[%" not in a+b
    exact = {int(x) for x in re.findall(r"\[=(\d+)\|", a+b) if int(x) <= maximum}
    return sorted(exact | {next(n for n in range(maximum+1) if n not in exact)})
