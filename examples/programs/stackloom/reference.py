"""Independent tree evaluator. Python parses expressions, never executes them."""
import ast
from collections import ChainMap
import operator
import re

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
       ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def show(x):
    return {bool: str(x).lower(), type(None): "nil"}.get(type(x), str(x))


def truth(x):
    return x is not None and x is not False


class Diagnostic(Exception):
    pass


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
            if head not in ("if", "else", "while", "let", "set", "print", "fn", "return"):
                head, tail = "do", text
            name = None
            if head == "fn":
                name, params = tail[:-1].split("(")
                name = name, [p.strip() for p in params.split(",") if p.strip()]
                tail = ""
            if head in ("let", "set"):
                name, tail = map(str.strip, tail.split("=", 1))
            if head == "return" and len(blocks) == 1:
                raise Diagnostic(f"{line_no}:{start+1}: return outside function")
            if "@" in text:
                raise Diagnostic(f"{line_no}:{start+text.index('@')+1}: unexpected byte")
            if head == "print" and not tail:
                raise Diagnostic(f"{line_no}:{m.end()}: expected expression")
            value = ast.parse(tail.replace("!", "~") if "!=" not in tail else tail,
                              mode="eval").body if tail else None
            children = []
            blocks[-1].append((head, name, value, children, line_no, start + 1))
            if end == "{":
                blocks.append(children)
    return root


def evaluate(source, pure=False):
    cache = {}
    class Return(Exception):
        pass

    env = ChainMap({"nil": None, "true": True, "false": False,
                    "len": lambda x: len(x.encode() if isinstance(x, str) else x),
                    "push": lambda x, v: x.append(v) or x,
                    "keys": lambda x: list(x), "str": show, "clock": lambda: 1729})
    output = []

    def expr(t):
        nonlocal env, line_no, offset
        if isinstance(t, ast.List):
            return [expr(x) for x in t.elts]
        if isinstance(t, ast.Subscript):
            obj, key = expr(t.value), expr(t.slice)
            if isinstance(obj, list) and not 0 <= key < len(obj):
                raise Diagnostic(f"{line_no}:{offset+t.value.end_col_offset}: bad index")
            return obj.get(key) if isinstance(obj, dict) else obj[key]
        if isinstance(t, ast.Call):
            if isinstance(t.func, ast.Name) and t.func.id == "map":
                return {}
            if isinstance(t.func, ast.Name) and t.func.id == "put":
                obj, key, value = map(expr, t.args)
                obj[key] = value
                return value
            fn = expr(t.func)
            args = [expr(x) for x in t.args]
            if callable(fn):
                return fn(*args)
            site = f"{line_no}:{offset+t.func.end_col_offset}"
            if not isinstance(fn, tuple):
                raise Diagnostic(f"{site}: not callable")
            ident, params, nodes, captured = fn
            if len(args) != len(params):
                raise Diagnostic(f"{line_no}:{offset+t.func.end_col_offset}: expected "
                                 f"{len(params)} arguments, got {len(args)}")
            if pure and tuple(args) in cache:
                return cache[tuple(args)]
            old, pos = env, (line_no, offset)
            env = captured.new_child(dict(zip(params, args)))
            try:
                block(nodes)
            except Return as r:
                if pure:
                    cache[tuple(args)] = r.args[0]
                return r.args[0]
            except Diagnostic as e:
                raise Diagnostic(f"{e}\n  in {ident} at {site}") from e
            finally:
                env = old
                line_no, offset = pos
            return None
        if isinstance(t, ast.Constant):
            return t.value
        if isinstance(t, ast.Name):
            if t.id not in env:
                raise Diagnostic(f"{line_no}:{offset+t.col_offset}: unknown name")
            return env[t.id]
        if isinstance(t, ast.UnaryOp):
            x = expr(t.operand)
            return -x if isinstance(t.op, ast.USub) else not truth(x)
        if isinstance(t, ast.Compare):
            return OPS[type(t.ops[0])](expr(t.left), expr(t.comparators[0]))
        if isinstance(t, ast.BinOp):
            a, b = expr(t.left), expr(t.right)
            col = offset + t.left.end_col_offset
            line = source.splitlines()[line_no-1]
            while col <= len(line) and line[col-1].isspace():
                col += 1
            if isinstance(t.op, ast.Add) and isinstance(a, str) and isinstance(b, str):
                return a + b
            if type(a) is not int or type(b) is not int:
                raise Diagnostic(f"{line_no}:{col}: expected number")
            if isinstance(t.op, (ast.Div, ast.Mod)):
                if b == 0:
                    raise Diagnostic(f"{line_no}:{col}: division by zero")
                q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
                return q if isinstance(t.op, ast.Div) else a - q * b
            result = OPS[type(t.op)](a, b)
            if not -(2 ** 63) <= result < 2 ** 63:
                raise Diagnostic(f"{line_no}:{col}: integer overflow")
            return result
        raise ValueError(ast.dump(t))

    line_no = offset = 0

    def block(nodes):
        nonlocal line_no, offset
        for head, name, t, children, line, col in nodes:
            line_no, offset = line, col + (0 if head == "do" else len(head) + 1)
            if head == "fn":
                ident, params = name
                env[ident] = ident, params, children, env
            elif head == "return":
                raise Return(expr(t))
            elif head == "while":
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
            elif head == "set":
                scope = next(layer for layer in env.maps if name in layer)
                scope[name] = expr(t)
            else:
                env[name] = expr(t)

    try:
        block(parse(source))
    except Diagnostic as e:
        return str(e) + "\n"
    return "".join(output)
