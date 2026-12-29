"""Model languages as sets of tuples. A rank of zero denotes absence."""
import itertools
import json
from functools import lru_cache


def values(spec, m):
    kinds = {"null": {1}, "false": {2}, "true": {3}, "bool": {2, 3},
             "int": set(range(4, m+5))}
    result = set()
    for term in spec.split("/"):
        if term in kinds:
            result.update(kinds[term])
        else:
            bounds = list(map(int, term.split("..")))
            result.update(range(4+bounds[0], 5+bounds[-1]))
    return result


@lru_cache(None)
def parse(text, m):
    flag, *words = text.split()
    fields = {}
    rules = []
    for word in words:
        if word[0] in ">~":
            a, b = word[1:].split(",")
            rules.append(("need" if word[0] == ">" else "exclude", a, b))
        else:
            k, rhs = word.split("=")
            fields[k[:-1]] = (k[-1] == "!", values(rhs, m))
    return flag == "+", fields, rules


def reasons(space, text, row):
    keys, m = space
    extra, fields, rules = parse(text, m)
    obj = {k: v for k, v in zip(keys, row) if v}
    missing = sorted(k for k, (must, _) in fields.items() if must and k not in obj)
    bad = sorted(k for k in obj.keys() & fields.keys() if obj[k] not in fields[k][1])
    forbidden = [] if extra else sorted(obj.keys() - fields.keys())
    errors = [f"{tag}({k})" for tag, group in
              [("missing", missing), ("value", bad), ("forbidden", forbidden)] for k in group]
    for kind, a, b in rules:
        if a in obj and ((kind == "need") != (b in obj)):
            errors.append(f"{kind}({a},{b})")
    return errors


@lru_cache(None)
def language(space, text):
    keys, m = space
    return {row for row in itertools.product(range(m+5), repeat=len(keys))
            if not reasons(space, text, row)}


def order(row):
    pairs = [(i, v) for i, v in enumerate(row) if v]
    return len(pairs), pairs


def dump(space, row):
    keys, m = space
    wire = ["absent", None, False, True, *range(m+1)]
    return json.dumps({k: wire[v] for k, v in zip(keys, row) if v},
                      sort_keys=True, separators=(",", ":"))


def least(space, text):
    rows = language(space, text)
    return dump(space, min(rows, key=order)) if rows else "empty"


def direction(space, a, b):
    sender = language(space, a)
    lost = sender - language(space, b)
    if lost:
        msg = min(lost, key=order)
        return "break " + dump(space, msg) + " " + ",".join(reasons(space, b, msg))
    return "included" if sender else "included empty"


def operations(text):
    return {name: schemas for name, *schemas in (op.split(";") for op in text.split("|"))}


def report(space, ops):
    parts = []
    for name in sorted(ops):
        request_a, response_a, request_b, response_b = ops[name]
        for client, req, server_req, server_res, res in [
            ("old", request_a, request_b, response_b, response_a),
            ("new", request_b, request_a, response_a, response_b),
        ]:
            parts.append(f"{name}.{client}.request " + direction(space, req, server_req))
            parts.append(f"{name}.{client}.response " + direction(space, server_res, res))
    return "|".join(parts)


def history(space, base, changes):
    ops = operations(base)
    revision = 0
    last = "r0 hits=0 " + report(space, ops)
    lines = [last]
    for change, error in changes:
        if error:
            lines.append("reject error " + error + " " + last)
            continue
        draft = {name: sides[:] for name, sides in ops.items()}
        for part in change.split("|"):
            name, side, schema = part.split(";")
            draft[name][int(side)] = schema
        # Each unchanged pair of requests or responses saves two directions.
        hits = 0
        for name in ops:
            for i in [0, 1]:
                if all(parse(ops[name][j], space[1]) == parse(draft[name][j], space[1])
                       for j in [i, i+2]):
                    hits += 2
        ops = draft
        revision += 1
        last = f"r{revision} hits={hits} " + report(space, ops)
        lines.append(last)
    return "#".join(lines)
