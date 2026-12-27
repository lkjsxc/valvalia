"""Finite selection model for the grammars in grammar.py."""

from grammar import INTS

MUTANTS = (
    "no-overlap", "closed-refs", "no-autoref", "no-deref", "borrow-first",
    "ignore-self-borrow", "move-out", "break-tie", "default-int", "default-float",
    "skip-nested", "ignore-bound", "ignore-second", "ignore-first", "skip-projection",
    "ignore-late", "late-first", "forget-result", "leak-rejected",
    "no-box-deref", "commit-intersection", "default-unresolved",
)


def overlap(headers, mutant):
    # Strip the common prefix. A constrained variable cannot be W<...>.
    # A downstream crate can implement the marker for &Local, but not
    # for &W<Local>. Unconstrained variables admit both substitutions.
    (a, bound), (b, _) = sorted(headers, key=lambda h: len(h[0]))
    if not b.startswith(a) or mutant == "no-overlap":
        return False
    return (a == b or not bound or
            ("W" not in b[len(a):] and mutant != "closed-refs"))


def ranks(depth, mutant):
    for d in range(depth, -1, -1):
        for r in ((d+1, d) if mutant == "borrow-first" else (d, d+1)):
            if r == d or mutant != "no-autoref":
                yield r
        if mutant == "no-deref":
            return


def choose(row, mutant="", delete=None):
    """Return the observable value or refusal, and identity of the winner."""
    if row.grammar == "literal":
        return literal(*row.args, mutant, delete)
    if row.grammar == "leak":
        _, shift = row.args
        # u16 satisfies A. Only u8 satisfies B and only signed integers
        # satisfy Neg in this integer domain. Neither admits u16.
        first = {"u16"}
        second = {"i32"} if shift else {"u8"}
        if first & second:
            return "9", 1
        if delete == 2:
            return "absent", None
        ty = next(iter(first)) if mutant == "leak-rejected" else "i32"
        if shift:
            bits = int(ty[1:])
            shifted = (65535 << 1) % (1 << bits)
            return ("3" if shifted > 65535 else "4"), 2
        return {"u16": "1", "i32": "2"}[ty], 2

    if row.grammar == "method":
        mask, left, right, depth, suffix = row.args
        borrowed, shape = False, "W"
        witness = {t for i, t in enumerate(INTS) if mask & (1 << i)}
        headers = [("&W", left), ("&&W", right)]
    else:
        headers, borrowed, (depth, shape, suffix) = row.args
        if overlap(headers, mutant):
            return "overlap", None
        witness = {"u16"}

    if mutant == "default-int" and not suffix:
        suffix = "i32"
    possible = {suffix} if suffix else set(INTS)
    for rank in ranks(depth, mutant):
        levels = rank - int(borrowed and mutant != "ignore-self-borrow")
        if levels < 0:
            continue
        receiver = "&"*levels + shape
        for k, (head, bound) in enumerate(headers, 1):
            if k == delete or bound == "-" or not receiver.startswith(head):
                continue
            if bound == "!" and mutant != "break-tie":
                return "tie", None
            if bound == "N" and mutant == "skip-nested":
                continue
            if bound in ("A", "N") and mutant != "ignore-bound":
                if receiver != head or not possible & witness:
                    continue
            if shape and depth and rank == 0 and mutant != "move-out":
                return "move", None
            return str(k), k
    return "absent", None


def literal(place, rule, different, use, mutant, delete):
    # A type outside these sets can neither satisfy a nonempty marker
    # nor be a suffix, a second constraint or a default in this product.
    default = "f64" if rule == "float" else "i32"
    possible = {"f32", "f64"} if rule == "float" else {"u8", *INTS}
    late = use[4:] if use.startswith("late") and mutant != "ignore-late" else None
    if use.startswith("typed"):
        possible = {use[5:]}
    elif late and mutant == "late-first":
        possible = {late}
    elif mutant == ("default-float" if rule == "float" else "default-int"):
        possible = {default}

    if place == "box" and mutant == "no-box-deref":
        return "absent", None
    a = {"u8", "u16"} if rule in ("two", "meet") else {"u16"}
    if rule == "none":
        a = set()
    if rule == "float":
        a = {"f32"}
    ambiguous = len(a & possible) > 1
    if rule in ("clash", "meet"):
        b = {"u8"} if rule == "clash" else {"u8", "i32"}
        if mutant == "ignore-first":
            a = b
        elif mutant != "ignore-second":
            a &= b
    if rule == "projection" and mutant == "skip-projection":
        a = set()
    if rule in ("nested", "inoption", "intuple") and mutant == "skip-nested":
        a = set()
    fits = possible & a
    if delete != 1 and fits:
        # Rust commits before later uses. Multiple witnesses for an
        # individual obligation can leave inference open until fallback.
        if late and late not in fits:
            return "late", None
        if not late and ambiguous and default not in fits:
            if mutant == "default-unresolved":
                return ("300" if different else "2"), 2
            if mutant != "commit-intersection" or len(fits) != 1:
                return "unresolved", None
        return "1", 1
    if delete == 2:
        return "absent", None
    return ("300" if different and mutant != "forget-result" else "2"), 2
