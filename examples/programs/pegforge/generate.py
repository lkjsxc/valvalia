"""Construct a tree first, then print its spelling and range annotation."""
import random


def expressions():
    rng = random.Random(704)
    answers = {}

    def build(depth):
        if not depth or rng.randrange(5) == 0:
            return rng.randrange(20)
        if rng.randrange(4) == 0:
            return ("neg", build(depth - 1))
        return (rng.choice("+-*"), build(depth - 1), build(depth - 1))

    def emit(node, start):
        if isinstance(node, int):
            s = str(node)
            return s, f"int-{s}@{start}:{start + len(s)}", node
        op, *args = node
        a, left, x = emit(args[0], start + 1)
        if op == "neg":
            return "-" + a, f"neg@{start}:{start + len(a) + 1}({left})", -x
        b, right, y = emit(args[1], start + len(a) + 2)
        s = f"({a}{op}{b})"
        end = start + len(s)
        tree = f"group@{start}:{end}({op}@{start+1}:{end-1}({left},{right}))"
        return s, tree, {"+": x+y, "-": x-y, "*": x*y}[op]

    while len(answers) < 32:
        text, tree, value = emit(build(3), 0)
        answers["X" + text] = f"{tree} = {value}"
    return answers


def configurations():
    import json
    answers = {}

    def emit(value, at, keys):
        if isinstance(value, (str, int)):
            s = json.dumps(value, ensure_ascii=False)
            tag = "str-" + value.encode().hex() if isinstance(value, str) else f"num-{value}"
            return s, f"{tag}@{at}:{at+len(s.encode())}"
        table = isinstance(value, dict)
        text = "{" if table else "["
        parts = []
        for name, child in (value.items() if table else enumerate(value)):
            if parts:
                text += ", "
            start = at + len(text.encode())
            if table:
                text += name + ": "
            word, subtree = emit(child, at + len(text.encode()), keys)
            text += word
            if table:
                end = at + len(text.encode())
                subtree = f"pair@{start}:{end}(key@{start}:{start+len(name)},{subtree})"
            parts.append(subtree)
        if table:
            keys.extend(value)
        text += "}" if table else "]"
        tag = "table" if table else "array"
        tree = f"{tag}@{at}:{at+len(text.encode())}"
        if parts:
            tree += "(" + ",".join(parts) + ")"
        return text, tree

    for value in [
        {}, [], "", 0, 'λ雪', 'a\nb\t"\\\r', {"a": [1, {}, {"a": 3}]},
        [{"item": i, "tags": ["red", "blue"]} for i in range(4)],
        {"first": {"nested": [[], ["月"]]}, "last": 123},
    ]:
        keys = ["keys"]
        text, tree = emit(value, 0, keys)
        answers["K" + text] = tree + " " + " ".join(keys)
    return answers
