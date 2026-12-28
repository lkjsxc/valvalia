"""Small independent Algorithm W witness. Environment scans, no levels or roots."""
from itertools import count


def free(t):
    if isinstance(t, int):
        return {t}
    return set().union(*(free(x) for x in t[1:]))


def replace(t, subst):
    if isinstance(t, int):
        return replace(subst[t], subst) if t in subst else t
    return (t[0], *(replace(x, subst) for x in t[1:]))


def display(t, names):
    if isinstance(t, int):
        return names.setdefault(t, chr(97 + len(names)))
    args = [display(x, names) for x in t[1:]]
    if t[0] == "pair":
        return "(" + ", ".join(args) + ")"
    if t[0] == "fn":
        return "(" + " -> ".join(args) + ")"
    if t[0] == "list":
        return "[" + args[0] + "]"
    return t[0]


def infer(expr):
    fresh = count().__next__
    subst = {}

    def norm(t):
        return replace(t, subst)

    def unify(a, b):
        a, b = norm(a), norm(b)
        if a == b:
            return
        if isinstance(a, int):
            if a in free(b):
                raise ValueError("infinite")
            subst[a] = b
        elif isinstance(b, int):
            unify(b, a)
        elif a[0] != b[0]:
            raise ValueError(f"mismatch {display(a, {})} vs {display(b, {})}")
        else:
            for x, y in zip(a[1:], b[1:], strict=True):
                unify(x, y)

    def visit(e, env):
        if isinstance(e, str):
            if e in ("true", "false"):
                return ("Bool",)
            if e.isnumeric():
                return ("Int",)
            ids, t = env[e]
            return replace(norm(t), {v: fresh() for v in ids})
        tag, *args = e
        if tag == "fun":
            name, body = args
            param = fresh()
            return ("fn", param, visit(body, env | {name: (set(), param)}))
        if tag == "let":
            name, value, body = args
            t = norm(visit(value, env))
            bound = set().union(*(free(norm(v)) - ids for ids, v in env.values()))
            return visit(body, env | {name: (free(t) - bound, t)})
        if tag == "app":
            fn, arg = [visit(x, env) for x in args]
            ret = fresh()
            unify(fn, ("fn", arg, ret))
            return ret
        if tag == "pair":
            return ("pair", *(visit(x, env) for x in args))
        if tag == "list":
            a = fresh()
            for item in args:
                unify(a, visit(item, env))
            return ("list", a)
        if tag == "if":
            unify(visit(args[0], env), ("Bool",))
            a, b = [visit(x, env) for x in args[1:]]
            unify(a, b)
            return a
        raise AssertionError(e)

    return display(norm(visit(expr, {})), {})


def source(e):
    if isinstance(e, str):
        return e
    tag, *args = e
    items = list(map(source, args))
    if tag == "list":
        return "[" + ", ".join(items) + "]"
    if tag == "pair":
        return "(" + ", ".join(items) + ")"
    return "(" + {"app": "{} {}", "let": "let {} = {} in {}",
                  "fun": "fun {} -> {}", "if": "if {} then {} else {}"}[tag].format(*items) + ")"


CONTROL = "fun f x -> let y = x in (y 1, y true)"


def inference_cases():
    calls = ("pair", ("app", "y", "1"), ("app", "y", "true"))
    bad = ("fun", "f", ("fun", "x", ("let", "y", "x", calls)))
    try:
        infer(bad)
    except ValueError as err:
        assert str(err) == "mismatch Int vs Bool"
        yield ["infer", CONTROL, f"1:{CONTROL.index('true') + 1} {err}"]
    else:
        raise AssertionError("captured parameter generalized")
    for body in ["x", "z", ("pair", "x", "z"), ("list", "x"),
                 ("if", "true", "x", "x"), ("fun", "w", ("pair", "w", "x"))]:
        expr = ("fun", "z", ("let", "y", ("fun", "x", body), calls))
        yield ["infer", source(expr), infer(expr)]


def coverage_cases():
    # Enumerate truth assignments and subtract matching values arm by arm.
    from itertools import product
    domain = set(product(["false", "true"], repeat=2))
    for values in [sorted(domain), sorted(domain)[:-1],
                   [("_", "_"), ("true", "_")],
                   [("true", "_"), ("true", "true"), ("false", "_")],
                   [("_", "false"), ("_", "true"), ("_", "_")]]:
        rest = domain.copy()
        source = "match (true,false) with"
        errors = []
        for p in values:
            source += " | "
            matched = {x for x in rest if all(a == "_" or a == b for a, b in zip(p, x))}
            if not matched:
                errors.append(f"1:{len(source)+1} unreachable arm")
            rest -= matched
            source += f"({p[0]},{p[1]}) -> 0"
        if rest:
            (x, y), = rest
            errors.insert(0, f"1:1 missing ({x}, {y})")
        yield ["infer", source + " end", "\n".join(errors) or "Int"]
