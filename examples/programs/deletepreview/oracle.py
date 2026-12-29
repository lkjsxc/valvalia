"""Exhaustive oracle for small exports, keeping original fields immutable."""


def paths(rows, roots):
    # Enumerate every simple root-to-child path. Keep its final edge with
    # its length; comparing the triples also breaks ties on parallel edges.
    best = {}

    def visit(path, parent, field):
        current = path[-1]
        cause = len(path) - 1, parent, field
        best[current] = min(best.get(current, cause), cause)
        for child, (_, fields) in rows.items():
            if child in path:
                continue
            for key, edge in fields.items():
                if edge == ("cascade", current):
                    visit(path + [child], current, key)

    for root in roots:
        visit([root], "-", "-")
    return best


def reasons(best, target=None):
    def line(name):
        depth, parent, field = best[name]
        return f"delete {name} {depth} {parent} {field}"

    if target is None:
        order = sorted(best, key=lambda name: (best[name][0], name))
        return ["plan", *map(line, order)]
    if target not in best:
        return [f"survives {target}"]
    result = ["path"]
    while target != "-":
        result.append(line(target))
        target = best[target][1]
    return result


def effects(rows, best):
    edits = {"clear": [], "block": []}
    for child, (_, fields) in sorted(rows.items()):
        if child in best:
            continue
        for key, edge in sorted(fields.items()):
            if edge and edge[1] in best:
                rule, parent = edge
                edits[rule].append((child, key, parent))
    lines = reasons(best)
    for rule, items in edits.items():
        lines.extend(" ".join((rule, *item)) for item in items)
    lines.append("blocked" if edits["block"] else "allowed")
    return lines
