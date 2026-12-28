"""Read-only comparison for one closed two-unit fragment.

The request is external. The second constructor input belongs to data.
Frame cleanup uses only key. Destruction follows key, data, tail order.
Neither fixture generation nor an output trace supplies an answer.
"""
from records import need

FIELDS = ('"key"', '"data"', '"tail"')
WRITE = ("stdout_write",)


def fields(ir, frame, piece, out, slot):
    name, kind, _ = ir.types[frame]
    need(name == "owner::Frame" and kind[:2] == ("struct sealed", "move")
         and kind[3::2] == (piece, slot, slot), "Frame representation")
    need(ir.types[piece] == ("owner::Piece", ("struct sealed", "move", '"log"', out, '"id"', 5), ())
         and ir.types[5] == ("u8", ("int", 8, "unsigned"), ())
         and ir.types[out] == ("Stdout", ("stdout",), ())
         and ir.types[slot] == ("owner::Slot", ("enum", "move"),
                                ('variant "Empty"', f'variant "Full" "0" {piece}', 'endtype')),
         "owned payloads")
    return kind[2::2]


def signature(ir, fn):
    def ty(slot):
        name, kind, _ = ir.types[slot]
        if kind[0] == "ref":
            return kind[1], ir.types[kind[2]][0]
        return name
    return (fn.name, tuple((ty(t), mut) for _, t, mut in fn.locals[:fn.arity]),
            ty(fn.result), fn.authority)


def binding(owner, client):
    """Follow the two destructor registrations and both method imports."""
    body, header, app = owner.program, owner.header, client.program
    need(not owner.imports and not owner.dependencies
         and client.dependencies == (("owner", owner.identity),), "provider selection")
    need(body.drops == ((17, 1), (18, 0)) and header.drops == ((10, 0), (11, 1))
         and app.drops == ((17, 3), (18, 4)), "destructor mapping")
    need(body.members == {17: (1, 2, 3), 18: (0, 1, 2, 3)} and not app.members,
         "representation access")
    for slot, numbers in body.members.items():
        members = tuple(sorted(body.functions[i].name for i in numbers))
        need(owner.seals[body.types[slot][0]] == ("owner", slot, members), "seal identity")
    need(len(header.functions) == len(body.functions) == 4 and len(app.functions) == 5
         and set(client.imports) == {0, 1, 3, 4}, "operation inventory")
    need(owner.effects == (WRITE, WRITE, WRITE, ("replace", "stdout_write"))
         and owner.roles == ((1, WRITE), (1, WRITE), (1, ()), (1, ("replace", "stdout_write"))),
         "authority")
    # The header sorts exports. The provider and client have different local orders.
    for i, h, c in ((0, 1, 4), (1, 0, 3), (2, 2, 0), (3, 3, 1)):
        fn = body.functions[i]
        need(client.imports[c] == ("owner", owner.identity, fn.name)
             and owner.origins[i] == client.origins[c]
             and signature(body, fn) == signature(header, header.functions[h])
             == signature(app, app.functions[c])
             and not app.functions[c].code and not header.functions[h].code,
             f"owner f{i} to import f{c}")
    names = fields(header, 10, 11, 9, 12)
    need(names == fields(body, 17, 18, 19, 20) == fields(app, 17, 18, 19, 20),
         "exact imported field order")
    return names


def constructor(fn):
    """Recover the source argument of each field, including Slot::Full."""
    values = {i: (i,) for i in range(3)}
    for index, row in enumerate(fn.code):
        match row:
            case "read", dst, "move", arg:
                values[dst] = values.pop(arg)
            case "int", dst, digit:
                values[dst] = digit
            case "struct", dst, log, digit:
                origin, = values.pop(log)
                need(values.pop(digit) == ord("2") + origin, "marker provenance")
                values[dst] = ("piece", origin)
            case "variant", dst, 1, piece:
                kind, origin = values.pop(piece)
                need(kind == "piece", "slot payload")
                values[dst] = ("full", origin)
            case "struct", dst, key, first, second:
                items = [values.pop(x) for x in (key, first, second)]
                need([item[0] for item in items] == ["piece", "full", "full"], "frame construction")
                values[dst] = tuple(item[1] for item in items)
            case "return", src if index == len(fn.code) - 1:
                need(len(values) == 1, "unused constructor operands")
                return values[src]
            case _:
                raise ValueError(f"constructor f2{fn.sites[index]}")
    raise ValueError("constructor exit")


def extraction(fn):
    """The only returning arm moves the old payload before dropping self."""
    borrow = fn.code[0]
    need(borrow[:-1] == ("borrow", 1, "mut", 0, "field"), "slot loan")
    need(fn.code[1:] == [
        ("variant", 2, 0), ("intrinsic", 3, '"replace"', 1, 2),
        ("tag-test-place", 4, 1, 3), ("if", 4), ("read", 5, "move", 3, "variant", 1, 0),
        ("assign", 5, 6), ("read", 7, "move", 6), ("drop", 3), ("drop", 0), ("return", 7),
        ("else",), ("tag-test-place", 8, 0, 3), ("if", 8), ("trap", '"empty slot"'), ("unit", 9),
        ("else",), ("trap", '"unreachable match"'), ("end",), ("end",),
        ("unit", 11), ("drop", 11), ("drop", 3),
    ], "replace, payload move or residual cleanup")
    return borrow[-1]


def caller(client, used):
    """The import of take survives even with no call to it."""
    main = client.program.functions[2]
    effects = ("replace", "stdout_write") if used else WRITE
    need(main.name == "app::main" and client.effects == (effects,)
         and client.roles == ((0, WRITE), (0, ("replace", "stdout_write")),
                              (1, effects), (0, WRITE), (0, WRITE)), "client roles")
    calls = [(i, row[2]) for i, row in enumerate(main.code) if row[0] == "call"]
    need(calls == ([(3, 0), (16, 0), (18, 1)] if used else [(3, 0)])
         and main.code[4] == ("drop", main.code[3][1]), "intact call and disposal")
    if used:
        need(main.code[16:20] == [("call", 19, 0, 16, 17, 18), ("read", 20, "move", 19),
                                  ("call", 21, 1, 20), ("assign", 21, 22)]
             and main.code[24] == ("intrinsic", 26, '"stdout_write"', 23, 25)
             and main.code[26:28] == [("read", 27, "move", 22), ("drop", 27)],
             "consumed receiver, boundary and caller disposal")


def review(owner, client, used):
    names = binding(owner, client)
    caller(client, used)
    piece, cleanup, make, take = owner.program.functions
    need(make.name.startswith("owner::Frame::make<") and take.name.startswith("owner::Frame::take<")
         and make.arity == 3 and make.result == 17 and take.arity == 1 and take.result == 18
         and take.locals[0][1:] == (17, 1) and make.authority == take.authority == WRITE,
         "operation signatures")
    origins = constructor(make)
    slot = extraction(take)
    move = f"f3{take.sites[0]} field {slot} from argument {origins[slot]}"
    if names != FIELDS or origins != (0, 1, 2):
        return f"refused order {origins} at f2{make.sites[-2]}, {move}"
    if origins[slot] != 1:
        return f"refused takes {names[slot]} at {move}"

    # A direct loan of data already violates the policy. No assumptions about
    # subsequent uses through the pattern binding are needed for that refusal.
    first = cleanup.code[0]
    if first[0] in ("borrow", "read") and first[3:6] == (0, "deref", "field") and first[6] != 0:
        return f"refused cleanup uses {names[first[6]]} at f1{cleanup.sites[0]}"
    need(piece.code == [
        ("borrow", 1, "mut", 0, "deref", "field", 0), ("read", 2, "copy", 0, "deref", "field", 1),
        ("array", 3, 2), ("borrow", 4, "shared", 3), ("slice-borrow", 5, "shared", 4, "deref"),
        ("drop", 4), ("intrinsic", 6, '"stdout_write"', 1, 5), ("drop", 6), ("drop", 3),
        ("unit", 7), ("drop", 0), ("return", 7),
    ], "piece cleanup")
    delta = cleanup.code[1][-1]
    need(cleanup.code == [
        ("read", 1, "copy", 0, "deref", "field", 0, "field", 1), ("int", 2, delta),
        ("binary", 3, '"-"', 1, 2), ("assign", 3, 4),
        ("borrow", 5, "mut", 0, "deref", "field", 0, "field", 0), ("read", 6, "copy", 4),
        ("array", 7, 6), ("borrow", 8, "shared", 7), ("slice-borrow", 9, "shared", 8, "deref"),
        ("drop", 8), ("intrinsic", 10, '"stdout_write"', 5, 9), ("drop", 10), ("drop", 7),
        ("unit", 11), ("drop", 4), ("drop", 0), ("return", 11),
    ] and delta <= ord("2"), "key cleanup or arithmetic")
    return f"accepted {move}, residual drop f3{take.sites[9]}, key minus {delta}"


def header_only(header):
    if fields(header, 10, 11, 9, 12) != FIELDS:
        return "refused private field order"
    return "unknown no owned result origin or cleanup footprint"
