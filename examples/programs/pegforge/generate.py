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
            return s, f"int@{start}:{start + len(s)}", node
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
