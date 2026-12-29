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
