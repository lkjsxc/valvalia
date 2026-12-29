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
