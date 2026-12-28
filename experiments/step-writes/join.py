"""One guarded join in Slot::joined, on already checked canonical IR."""
import argparse
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

import audit
from audit import require
import loans


class Write(NamedTuple):
    path: tuple[str, str]
    arg: int
    old: int
    new: int

    def apply(self, phases):
        require(phases[self.arg] == self.old, 'stale phase')
        after = list(phases)
        after[self.arg] = self.new
        return tuple(after)


@dataclass(frozen=True)
class Row:
    guard: bool | None
    phases: tuple[int, int]
    first: Write


@dataclass(frozen=True)
class Join:
    branch: str
    choose: str
    rows: tuple[Row, Row]
    origins: dict[bool, int]
    store: tuple[str, str]
    value: int

    def targets(self, row):
        return {arg for flag, arg in self.origins.items()
                if row.guard is None or row.guard == flag}

    def second(self, row):
        targets = self.targets(row)
        if len(targets) != 1:
            return None
        arg, = targets
        return Write(self.store, arg, row.phases[arg], self.value)

    def verdict(self, row):
        for step in (row.first, self.second(row)):
            if step is None:
                return 'unknown multiple roots at ' + ' > '.join(self.store)
            if (step.old, step.new) not in {(0, 1), (1, 2)}:
                return f'refused arg{step.arg} {step.old}->{step.new} at ' + ' > '.join(step.path)
        return 'accepted'


def setter(fn, byte_ref):
    """Require the entire leaf body, including its single store through arg0."""
    require(fn.count == 1 and fn.types[0] == byte_ref and fn.result == 0, 'setter type')
    match fn.code:
        case [[_, 'int', src, value], [site, 'assign', stored, '0', 'deref'],
              [_, 'unit', _], [_, 'drop', _], [_, 'unit', _],
              [_, 'drop', '0'], [_, 'return', _]] if src == stored:
            return site, int(value)
        case _:
            raise audit.Unknown('unsupported setter')


def effects(fn, shared):
    """Omit scalar observations, retaining Boolean definitions and phase effects."""
    for op in fn.code:
        match op:
            case [_, 'drop' | 'unit', _]:
                continue
            case ([_, 'read', out, 'copy', *_] | [_, 'assign', _, out] |
                  [_, 'intrinsic', out, 'cast', _] | [_, 'int', out, _] |
                  [_, 'binary', out, '+' | '*', _, _]) if fn.types[int(out)] in (0, 3, 5):
                continue
            case [_, 'borrow', _, 'shared', _, 'deref']:
                continue
            # The closing invariant checks take only &Slot or bool. Neither
            # gives access to a mutable byte in these two plain records.
            case [_, 'call', out, _, arg] if fn.types[int(arg)] in (shared, 1):
                yield (fn.types[int(arg)], fn.types[int(out)])
            case _:
                yield op


def analyze(text, target):
    """Read the caller once with two distinct zero slots and no Boolean value."""
    types, functions = audit.parse(text)
    require(types[0] == 'type "()" unit' and types[3] == 'type "i64" int 64 signed',
            'scalar types')
    slot = types.index('type "Slot" struct sealed move "phase" 5 "tag" 5')
    mutable = types.index(f'type "&mut t{slot}" ref mut {slot}')
    shared = types.index(f'type "&t{slot}" ref shared {slot}')
    byte_ref = types.index('type "&mut t5" ref mut 5')
    fn = functions[target]
    require(fn.count == 3 and fn.types[:3] == [mutable, mutable, 1], 'caller inputs')

    # Both copies must refer to the unchanged entry Boolean. Follow the
    # returned loan through its local and reborrow to the second preparation.
    match list(effects(fn, shared)):
        case [[_, 'read', flag, 'copy', '2'], [branch, 'if', test],
              [_, 'borrow', left, 'mut', yes, 'deref', 'field', '0'],
              [a, 'call', _, prepare, x], [_, 'else'],
              [_, 'borrow', right, 'mut', no, 'deref', 'field', '0'],
              [b, 'call', _, other, y], [_, 'end'],
              [_, 'borrow', p, 'mut', u, 'deref', 'field', '0'],
              [_, 'borrow', q, 'mut', v, 'deref', 'field', '0'],
              [_, 'read', copy, 'copy', '2'], [call, 'call', result, helper, px, qx, selector],
              [_, 'assign', source, local], [_, 'borrow', loan, 'mut', base, 'deref'],
              [final, 'call', _, last, dest], *closing, [_, 'return', _]]:
            require(closing == [(shared, 1), (1, 0)] * 2, 'expected two invariant checks')
            require(flag == test and copy == selector, 'disconnected Boolean')
            require(prepare == other == last and left == x and right == y, 'preparation')
            require({u, v} == {'0', '1'} and {yes, no} <= {u, v}, 'slot roots')
            require((p, q) == (px, qx) and result == source and local == base and loan == dest,
                    'disconnected result loan')
        case _:
            raise audit.Unknown('unsupported caller')

    site, value = setter(functions[int(prepare)], byte_ref)
    store = f'f{prepare}{site}'

    def incoming(guard, root, where):
        step = Write((f'f{target}{where}', store), int(root), 0, value)
        return Row(guard, step.apply((0, 0)), step)

    rows = (incoming(True, yes, a), incoming(False, no, b))
    summary = loans.derive(functions, int(helper))
    choices = loans.verify(text, summary)
    # Map helper parameter positions to actual caller places before matching guards.
    origins = {flag: int((u, v)[arg]) for flag, arg in choices.items()}
    return Join(f'f{target}{branch}', f'f{target}{call}', rows, origins,
                (f'f{target}{final}', store), value)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ir', type=Path)
    parser.add_argument('target', type=int, help='zero-based caller function number')
    args = parser.parse_args()
    try:
        join = analyze(args.ir.read_text(), args.target)
        print('branch', join.branch, 'choose', join.choose, 'origins', join.origins)
        for row in join.rows:
            print(row, join.second(row), join.verdict(row))
            print('  erased', join.verdict(replace(row, guard=None)))
    except (audit.Unknown, ValueError, LookupError, TypeError) as e:
        parser.exit(2, f'unknown: {e}\n')
