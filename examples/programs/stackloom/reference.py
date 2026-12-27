"""Independent tree evaluator. Python parses expressions, never executes them."""
import ast
import operator
import re

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
       ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def show(x):
    return {bool: str(x).lower(), type(None): "nil"}.get(type(x), str(x))


def truth(x):
    return x is not None and x is not False


def parse(source):
    root = []
    blocks = [root]
    for line_no, line in enumerate(source.splitlines(), 1):
        for m in re.finditer(r'([^;{}]*)([;{}])', line.split("#")[0]):
            body, end = m.groups()
            start = m.start() + len(body) - len(body.lstrip())
            text = body.strip()
            if end == "}":
                blocks.pop()
                continue
            head, _, tail = text.partition(" ")
            if head not in ("if", "else", "while", "let", "set", "print"):
                head, tail = "do", text
            name = None
            if head in ("let", "set"):
                name, tail = map(str.strip, tail.split("=", 1))
            value = ast.parse(tail.replace("!", "~") if "!=" not in tail else tail,
                              mode="eval").body if tail else None
            children = []
            blocks[-1].append((head, name, value, children, line_no, start + 1))
            if end == "{":
                blocks.append(children)
    return root


def evaluate(source):
    env = {"nil": None, "true": True, "false": False}
    output = []

    def expr(t):
        if isinstance(t, ast.Constant):
            return t.value
        if isinstance(t, ast.Name):
            return env[t.id]
        if isinstance(t, ast.UnaryOp):
            x = expr(t.operand)
            return -x if isinstance(t.op, ast.USub) else not truth(x)
        if isinstance(t, ast.Compare):
            return OPS[type(t.ops[0])](expr(t.left), expr(t.comparators[0]))
        if isinstance(t, ast.BinOp):
            a, b = expr(t.left), expr(t.right)
            if isinstance(t.op, (ast.Div, ast.Mod)):
                q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
                return q if isinstance(t.op, ast.Div) else a - q * b
            return OPS[type(t.op)](a, b)
        raise ValueError(ast.dump(t))

    def block(nodes):
        for head, name, t, children, line, col in nodes:
            if head == "while":
                while truth(expr(t)):
                    block(children)
            elif head == "if":
                taken = truth(expr(t))
                if taken:
                    block(children)
            elif head == "else":
                if not taken:
                    block(children)
            elif head == "print":
                output.append(show(expr(t)) + "\n")
            elif head == "do":
                expr(t)
            else:
                env[name] = expr(t)

    block(parse(source))
    return "".join(output)
