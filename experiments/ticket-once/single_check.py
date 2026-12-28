"""Fixture-specific advice on admitted IR. No source, function or adapter name lookup."""
from dataclasses import dataclass
import re

from reader import Refused, Unknown, require


# Independent requests over numeric functions in paired.vvair. Each request names
# the entry, the sealed factory, the consumer and the opaque predicate boundary.
@dataclass(frozen=True)
class Request:
    root: int
    factory: int
    consumer: int
    predicate: int
    direct: bool = False
    resumed: bool = False
    zero: bool = False


ROUTES = {
    'ready': Request(19, 46, 41, 3, direct=True),
    'first': Request(20, 40, 41, 3),
    'cargo_ready': Request(21, 82, 83, 4, direct=True),
    'cargo_first': Request(22, 84, 83, 4),
    'pending_ready': Request(23, 86, 87, 5, direct=True),
    'pending_first': Request(24, 88, 87, 5),
    'resumed': Request(6, 40, 41, 3, resumed=True),
    'capped': Request(7, 42, 41, 3, zero=True),
    'with_drop': Request(9, 40, 44, 43),
    'eager': Request(11, 46, 41, 3, direct=True),
}
SEARCH = {'early': (12, 48), 'late': (13, 51)}
MARK, RANGE, ADVANCE, TAKE, NEXT, REPLACE, PULL = 2, 38, 39, 47, 59, 89, 106
ITEM, CONTEXT, ANSWER, END, MUTATED = (object() for _ in range(5))


@dataclass(frozen=True)
class Position:
    offset: int


@dataclass
class Slot:
    value: object = None


class Product:
    def __init__(self, values, tag=None):
        self.fields = [Slot(x) for x in values]
        self.tag = tag


def copy_value(value):
    if isinstance(value, Product):
        return Product([copy_value(s.value) for s in value.fields], value.tag)
    return value  # scalars, origins and references


def place(locals_, path):
    index, *rest = path
    slot = locals_[int(index)]
    while rest:
        op = rest.pop(0)
        if op == 'deref':
            slot = slot.value
        else:
            require(op in ('variant', 'field'), 'unmodeled projection')
            if op == 'variant':
                require(slot.value.tag == int(rest.pop(0)), 'variant mismatch')
            slot = slot.value.fields[int(rest.pop(0))]
    return slot


def layout(unit, ty):
    # Keep representation, field order, types and tags. Erase labels only.
    return re.sub(r'"[^"]+" ?', '', unit.types[ty]).strip()


def verify(condition, reason):
    if not condition:
        raise Refused(reason)


class Path:
    """Replay supported instructions and direct calls, keeping mutable slot identity."""

    def __init__(self, unit, predicate, length=None, answer=None):
        self.unit = unit
        self.predicate = predicate
        self.length = length
        self.answer = answer   # both possible first answers for a reusable filter
        self.stack = []
        self.ticket = Product([object()])
        self.request = None
        self.cursor = self.take = self.one = self.input = None
        self.events = []
        self.calls = []
        self.guarded = set()

    def binary(self, op, a, b):
        if self.answer is not None and (a is MUTATED or b is MUTATED):
            return MUTATED
        if isinstance(a, Position):
            # Distance 2 represents the entire tail of lengths >= 2. There
            # can be one prior advance and one demanded range item.
            if op == '">="' and b is END:
                require(self.length != 2 or a.offset < 2, 'range partition exhausted')
                if a.offset < self.length:
                    self.guarded.add(a)
                    return False
                return True
            if op == '"+"' and b == 1 and a in self.guarded:
                return Position(a.offset + 1)
        require(type(a) is int and type(b) is int, 'unmodeled scalar or callback dependence')
        if op == '"=="':
            return a == b
        if op == '"<"':
            return a < b
        if op == '">="':
            return a >= b
        if op == '"+"':
            return a + b
        if op == '"-"':
            require(a >= b, 'unproved subtraction')
            return a - b
        if op == '"*"':
            return a * b
        raise Unknown(f'unsupported binary {op}')

    def call(self, number, args, site):
        fn = self.unit.functions[number]
        require(len(args) == fn.arity, 'arity')
        if number == self.predicate:
            verify(not self.calls, f'{site} second callback #{number} possible after answer {self.answer}')
            if self.answer is not None:
                # Only the count can be written through these filter captures.
                # Its value cannot justify avoiding a later call.
                counter, key = args[0].value.fields
                require(isinstance(counter.value, Slot) and isinstance(key.value, Slot),
                        'unmodeled filter environment')
                counter.value.value = MUTATED
            self.calls.append(args)
            self.events.append('predicate')
            return ANSWER if self.answer is None else self.answer
        if number == MARK:
            # A visible effect is itself a boundary. Do not erase a pull
            # merely because it produces the empty variant.
            self.events.append(('effect', site))
            return None
        require(number not in self.stack and all(row.startswith('return-leaf ') for row in fn.metadata),
                f'unsupported call #{number}')
        for ty in fn.locals:
            require(ty not in self.unit.destructors,
                    f'#{number} owns type {ty} with a destructor, unused capture cleanup not modeled')
        start = len(self.events)
        self.stack.append(number)
        value = self.execute(fn, args)
        self.stack.pop()
        if fn.result == 25 and value.tag == 0:
            for event in self.events[start:]:
                if isinstance(event, tuple) and event[0] == 'effect':
                    raise Unknown(f'{event[1]} effect in pull #{number} before returning None')
        if self.request:
            self.observe(number, args, value, site)
        return value

    def observe(self, number, args, value, site):
        # Observe the actual operands after replaying each entire body.
        req = self.request
        if number == RANGE:
            self.cursor = value
        elif number == ADVANCE:
            verify(args[0].value is self.cursor, f'{site} different range advanced')
        elif number == TAKE:
            verify(args[0] is self.cursor, f'{site} different cursor in take')
            verify(args[1] == int(not req.zero), f'{site} unexpected take limit {args[1]}')
            self.take = value
        elif number == req.factory:
            verify(value.fields[1].value is self.ticket,
                   f'{site} factory #{number} returned a replacement owner')
            self.one = value
            self.input = value.fields[0].value
            verify(self.input.tag == int(not req.direct), f'{site} wrong input variant')
        elif number == req.consumer:
            verify(args[0] is self.one, f'{site} different sealed owner')
        elif number == NEXT:
            verify(args[0].value is self.take, f'{site} different take advanced')
        elif number == REPLACE:
            verify(args[0] is self.input.fields[0], f'{site} different option drained')
        elif number == PULL:
            verify(args[0].value is self.input, f'{site} different input pulled')
        else:
            return
        self.events.append(number)

    def execute(self, fn, args):
        slots = [Slot() for _ in fn.locals]
        for slot, value in zip(slots, args):
            slot.value = value

        def get(index):
            return slots[int(index)].value

        # Only the count/filter controls have loops. Each continued
        # iteration must have advanced the callback count. A second
        # callback already refutes the claim, for either first answer.
        pc = 0
        frames = []
        active = True
        while pc < len(fn.ops):
            loc, op, *a = fn.ops[pc]
            pc += 1
            site = f'#{fn.number}{loc}'
            if op in ('if', 'loop'):
                frames.append((op, active, pc, len(self.calls)))
                if active and op == 'if':
                    test = get(a[0])
                    require(type(test) is bool, f'{site} nonstructural condition')
                    active = test
                continue
            if op == 'else':
                active = frames[-1][1] and not active
                continue
            if op == 'end':
                kind, parent, _, _ = frames.pop()
                require(kind != 'loop' or not active, 'loop fallthrough')
                active = parent
                continue
            if not active:
                continue
            if op == 'continue':
                while frames[-1][0] != 'loop':
                    frames.pop()
                _, _, pc, count = frames[-1]
                require(len(self.calls) > count, f'{site} loop progress unknown')
                frames[-1] = ('loop', True, pc, len(self.calls))
                continue
            if op == 'break':
                # The pinned count loop breaks inside its first if.
                require([f[0] for f in frames] == ['loop', 'if'], 'unmodeled break')
                frames[-1] = ('if', False, 0, 0)
                active = False
                continue
            if op == 'return':
                return get(a[0])
            if op == 'drop':
                require(len(a) == 1, 'partial cleanup')
                slots[int(a[0])].value = None
                continue
            if op == 'assign':
                place(slots, a[1:]).value = get(a[0])
                continue
            if op == 'int':
                ty = fn.locals[int(a[0])]
                value = int(a[1])
                if ty == 1:
                    value = bool(value)
                elif ty == 4 and value == -1:
                    value = (1 << 64) - 1
            elif op == 'unit':
                value = None
            elif op == 'struct':
                value = Product([get(i) for i in a[1:]])
            elif op == 'variant':
                value = Product([get(i) for i in a[2:]], int(a[1]))
            elif op == 'tag-test-place':
                value = place(slots, a[2:]).value.tag == int(a[1])
            elif op == 'borrow':
                value = place(slots, a[2:])
            elif op == 'read':
                src = place(slots, a[2:])
                if a[1] == 'copy':
                    value = copy_value(src.value)
                else:
                    require(a[1] == 'move', 'unknown read mode')
                    value, src.value = src.value, None
            elif op == 'binary':
                value = self.binary(a[1], get(a[2]), get(a[3]))
            elif op == 'unary' and a[1] == '"!"':
                require(type(get(a[2])) is bool, 'unknown negation')
                value = not get(a[2])
            elif op == 'intrinsic' and a[1] == '"replace"':
                dest = get(a[2])
                value, dest.value = dest.value, get(a[3])
            elif op == 'intrinsic' and a[1] == '"assert"':
                verify(get(a[2]) is True, f'{site} terminal empty check fails')
                self.events.append('checked')
                value = None
            elif op == 'intrinsic' and a[1] == '"cast"' and self.answer is not None:
                value = get(a[2])
            elif op == 'call':
                target = int(a[1])
                inputs = [get(i) for i in a[2:]]
                if self.request and target == TAKE:
                    require(fn.number == self.request.factory and
                            fn.ops[pc-2][1:3] == ('int', a[3]), f'{site} nonliteral take')
                value = self.call(target, inputs, site)
            else:
                raise Unknown(f'{site} unsupported {op}')
            slots[int(a[0])].value = value
        raise Unknown('no normal return')


def check_route(unit, req):
    owner = unit.functions[req.root].locals[0]
    sealed = unit.functions[req.factory].result
    result = unit.functions[req.root].result
    require(layout(unit, owner).startswith('type struct consume '), 'expected linear owner')
    require(layout(unit, sealed) == f'type struct sealed move 24 {owner}', 'sealed input and ticket')
    require(layout(unit, result) == f'type enum move variant 1 variant {owner}', 'result layout')
    require(layout(unit, 25) == 'type enum copy variant variant 2', 'option layout')
    require(layout(unit, 26) == 'type struct move 2 2', 'range layout')
    require(layout(unit, 27) == 'type struct move 26 4', 'take layout')
    require(layout(unit, 24) == 'type enum move variant 25 variant 27', 'input layout')
    root = unit.functions[req.root]
    consumer = unit.functions[req.consumer]
    predicate = unit.functions[req.predicate]
    require(consumer.locals[:2] == [sealed, 29] and consumer.result == result, 'consumer signature')
    require(predicate.locals[predicate.arity-3:predicate.arity] == [2, owner, 29]
            and predicate.result == 1, 'predicate signature')
    paths = []
    for length in ([0, 1] if req.direct else [0, 1, 2]):
        path = Path(unit, req.predicate, length)
        path.request = req
        expected = []
        if req.direct:
            option = Product([ITEM], 1) if length else Product([], 0)
            args = [option] if root.arity == 3 else []
            item = ITEM
        else:
            args = [Position(0), END]
            item = Position(int(req.resumed))
            expected += [RANGE] + ([ADVANCE] if req.resumed else []) + [TAKE]
        value = path.call(req.root, [path.ticket, *args, CONTEXT], 'entry')
        occupied = length > int(req.resumed) and not req.zero
        expected += [req.factory]
        expected += [REPLACE] if req.direct else ([] if req.zero else [ADVANCE]) + [NEXT]
        expected += [PULL]
        if occupied:
            expected += ['predicate', REPLACE if req.direct else NEXT, PULL, 'checked']
        expected += [req.consumer]
        verify(path.events == expected, f'call order expected {expected}, got {path.events}')
        verify(path.calls == ([[item, path.ticket, CONTEXT]] if occupied else []),
               'wrong item, incoming owner or context')
        verify(value.tag == (0 if occupied else 1) and len(value.fields) == 1
               and value.fields[0].value is (ANSWER if occupied else path.ticket),
               'expected original Boolean or incoming owner')
        paths.append('item' if occupied else 'empty')
    return f'#{req.root} via #{req.factory}, #{req.consumer} to #{req.predicate} ' + '/'.join(paths)


def audit(unit, name):
    try:
        if name in SEARCH:
            root, callback = SEARCH[name]
            for answer in (True, False):
                path = Path(unit, callback, answer=answer)
                path.call(root, [object()], 'entry')
                require(len(path.calls) == 1, 'first filter call missing')
            return 'accepted', f'#{root} one call to #{callback} for either answer'
        return 'accepted', check_route(unit, ROUTES[name])
    except Refused as e:
        return 'refused', str(e)
    except (Unknown, AttributeError, IndexError, TypeError, ValueError, RecursionError) as e:
        return 'unknown', str(e)
