"""Conditional origins for the two-arm byte loan in slots.vva. Advice only."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Arm:
    selector: int
    value: bool
    leaf: int
    origin: int


@dataclass(frozen=True)
class Summary:
    function: int
    arms: tuple[Arm, ...]


class Rejected(ValueError):
    """Do not use this candidate to refine the declared union."""


def derive(functions, number):
    """Propagate parameter positions forward through each arm of one if."""
    fn = functions[number]
    names = {str(i): i for i in range(fn.count)}
    before = yes = result = selector = None
    for row in fn.code:
        match row:
            case ['return-leaf', leaf, 'bound', *_]:
                result = int(leaf)
            case [_, 'read', out, 'copy', src] | [_, 'borrow', out, 'mut', src, 'deref']:
                names[out] = names[src]
            case [_, 'assign', src, out]:
                names[out] = names[src]
            case [_, 'if', condition] if before is None:
                selector = names[condition]
                before = names.copy()
            case [_, 'else'] if before is not None and yes is None:
                yes, names = names, before
            case [_, 'end'] | [_, 'drop', _]:
                continue
            case [_, 'return', src] if yes is not None and result is not None:
                return Summary(number, (Arm(selector, True, result, yes[src]),
                                        Arm(selector, False, result, names[src])))
            case _:
                raise Rejected(f'unsupported producer instruction {row}')
    raise Rejected('missing return')


def verify(text, summary):
    """Read canonical, checked IR afresh and trace the returned local backwards."""
    def need(ok, reason):
        if not ok:
            raise Rejected(reason)

    functions = text.split('\nfn ')[1:]
    n = summary.function
    need(type(n) is int and 0 <= n < len(functions), 'function')
    header, contract, *body = functions[n].split('\nendfn', 1)[0].splitlines()
    types = [line for line in text.splitlines() if line.startswith('type ')]
    need(types[1] == 'type "bool" bool' and types[5] == 'type "u8" int 8 unsigned', 'scalar types')
    ref = str(types.index('type "&mut t5" ref mut 5'))
    need(header == f'"choose" 3 {ref}' and contract == 'return-leaf 0 bound 0 or 1',
         'expected the two-root return leaf')
    locals_ = [line.split()[-2] for line in body if line.startswith('local ')]
    need(locals_[:3] == [ref, ref, '1'], 'expected two mutable bytes and a Boolean')
    code = body[len(locals_):]
    need(all(line.startswith('@') for line in code), 'unexpected metadata')

    # Require the entire diamond, including the join and the only return.
    # Neither the borrow sites nor their order in the union identify the roots.
    match [line.split()[1:] for line in code]:
        case [['read', flag, 'copy', '2'], ['if', test],
              ['borrow', left, 'mut', x, 'deref'], ['assign', a, dst],
              ['else'],
              ['borrow', right, 'mut', y, 'deref'], ['assign', b, other],
              ['end'], ['drop', '2'], ['drop', '1'], ['drop', '0'], ['return', ret]]:
            need(test == flag and dst == other == ret and a == left and b == right,
                 'disconnected selector or result')
            need(x in ('0', '1') and y in ('0', '1'), 'unexpected input leaf')
            actual = {True: int(x), False: int(y)}
        case _:
            raise Rejected('unsupported helper body')

    verified = {}
    for arm in summary.arms:
        need(type(arm.value) is bool and type(arm.selector) is int and arm.selector == 2,
             'wrong guard')
        need(arm.value not in verified, 'overlapping guards')
        need(type(arm.leaf) is int and arm.leaf == 0, 'wrong return leaf')
        need(type(arm.origin) is int and arm.origin == actual[arm.value],
             f'guard {arm.value} returns arg{actual[arm.value]}, claimed arg{arm.origin}')
        verified[arm.value] = arm.origin
    need(verified.keys() == {False, True}, 'incomplete guards')
    return verified
