"""Advisory replay of the small, already checked programs in this experiment."""
import argparse
from dataclasses import dataclass, field
import operator
from pathlib import Path
import shlex

import loans


class Unknown(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Unknown(reason)


@dataclass(eq=False)
class Record:
    # Identity is storage. Replacing the record changes its fields in place.
    fields: list


@dataclass(frozen=True)
class Ref:
    root: Record
    index: int | None = None
    # Keep the concrete target for execution, the declared origins for advice.
    origins: frozenset = frozenset()

    def places(self):
        return self.origins or {(self.root, self.index)}

    def read(self):
        return self.root if self.index is None else self.root.fields[self.index]


@dataclass
class Call:
    path: tuple
    roots: dict[Record, int]
    inputs: tuple
    writes: list = field(default_factory=list)

    def observe(self, path, dest, value):
        places = dest.places()
        if not any(r in self.roots and i in (None, 0) for r, i in places):
            return
        if len(places) > 1:
            # No old/new claim from the concrete choice, even on equal inputs.
            self.writes.append((path, None, None, None))
            return
        [(root, index)] = places
        old = root.fields[0]
        new = value.fields[0] if index is None else value
        self.writes.append((path, self.roots[root], old, new))

    def verdict(self, policy):
        if policy in ('zero', 'all'):
            entries = {0} if policy == 'zero' else {0, 1, 2}
            for i in self.roots.values():
                record = self.inputs[i]
                if record[0] not in entries:
                    return f'refused entry arg{i}={record[0]}'

            def legal(old, new):
                return (old, new) in {(0, 1), (1, 2)}
        else:
            ((available, cap, period, last), now) = self.inputs
            require(period > 0 and now >= last and available <= cap, 'bucket inputs')
            earned = (now - last) // period

            def legal(old, new):
                if policy == 'change' and new == old:
                    return False
                return 0 <= new <= cap and new in (old - 1, min(cap, old + earned))

        for path, arg, old, new in self.writes:
            where = ' > '.join(path[len(self.path):])
            if arg is None:
                return f'unknown multiple roots at {where}'
            if not legal(old, new):
                return f'refused arg{arg} {old}->{new} at {where}'
        return 'accepted'


@dataclass
class Function:
    name: str
    count: int
    result: int
    types: list = field(default_factory=list)
    code: list = field(default_factory=list)


def parse(text):
    lines = text.splitlines()
    require(lines[0] == 'valvalia-ir 1', 'IR header')
    types, functions = [], []
    body = None
    for line in lines[1:]:
        if line.startswith('fn '):
            _, name, count, result, *_ = shlex.split(line)
            body = Function(name, int(count), int(result))
            functions.append(body)
        elif line == 'endfn':
            body = None
        elif line.startswith('type '):
            types.append(line)
        elif line.startswith('destructor '):
            raise Unknown('destructors')
        elif line.startswith('local '):
            body.types.append(int(shlex.split(line)[2]))
        elif body is not None:
            body.code.append(shlex.split(line))
    return types, functions


OPS = {'+': operator.add, '-': operator.sub, '*': operator.mul, '/': operator.floordiv,
       '<': operator.lt, '<=': operator.le, '>': operator.gt, '==': operator.eq}


def replay(text, entry, target, policy, *, summary=None):
    choice = loans.verify(text, summary) if summary is not None else None
    types, functions = parse(text)
    slot = policy in ('zero', 'all')
    require(types[5] == 'type "u8" int 8 unsigned' and
            types[4] == 'type "usize" int 64 unsigned' and
            types[3] == 'type "i64" int 64 signed', 'scalar layout')
    layout = ('type "Slot" struct sealed move "phase" 5 "tag" 5' if slot else
              'type "Bucket" struct move "available" 4 "cap" 4 "period" 4 "last" 4')
    record = types.index(layout)
    mutable = types.index(f'type "&mut t{record}" ref mut {record}')
    selected = functions[target]
    indices = [i for i in range(selected.count) if selected.types[i] == mutable]
    require(indices, 'expected mutable record arguments')
    calls = []

    def invoke(number, args, stack=(), path=(), watch=None):
        fn = functions[number]
        require(len(args) == fn.count and number not in stack, 'arity or recursion')
        if number == target:
            refs = [args[i] for i in indices]
            require(all(isinstance(r, Ref) and r.index is None and not r.origins for r in refs),
                    'unresolved argument')
            roots = {r.root: i for r, i in zip(refs, indices)}
            require(len(roots) == len(indices), 'overlapping arguments')
            inputs = args.copy()
            for root, i in roots.items():
                inputs[i] = tuple(root.fields)
            watch = Call(path, roots, tuple(inputs))
            calls.append(watch)
        values = {str(i): v for i, v in enumerate(args)}
        # Canonical structured IR. Only the selected arm executes.
        active = [True]
        origins = frozenset()

        def place(base, steps):
            obj = values[base]
            if steps[:1] == ['deref']:
                require(isinstance(obj, Ref), 'expected a loan')
                ref = obj
                steps = steps[1:]
            else:
                require(isinstance(obj, Record), 'expected a record')
                ref = Ref(obj)
            if not steps:
                return ref
            require(len(steps) == 2 and steps[0] == 'field' and
                    ref.index is None and not ref.origins, 'unsupported projection')
            return Ref(ref.root, int(steps[1]))

        def store(dest, value):
            if watch is not None:
                watch.observe(here, dest, value)
            if dest.index is None:
                old = Record(dest.root.fields)
                dest.root.fields = value.fields.copy()
                return old
            old = dest.read()
            dest.root.fields[dest.index] = value
            return old

        for site, *op in fn.code:
            here = path + (f'f{number}{site}',)
            if op[0] == 'if':
                active.append(active[-1] and bool(values[op[1]]))
                continue
            if op[0] == 'else':
                active[-1] = active[-2] and not active[-1]
                continue
            if op[0] == 'end':
                active.pop()
                continue
            if not active[-1]:
                continue
            match op:
                case [_, 'param:0'] if site == 'requires':
                    require(values['0'] is True, 'invariant guard')
                case ['0', 'bound', *sources] if site == 'return-leaf':
                    # A byte has no proper subplace, so bound identifies the
                    # incoming field exactly once the origin is unique.
                    require(types[fn.result] == 'type "&mut t5" ref mut 5' and
                            all(fn.types[int(k)] == fn.result for k in sources[::2]) and
                            sources[1::2] == ['or'] * (len(sources) // 2), 'return origins')
                    origins = frozenset(p for k in sources[::2] for p in values[k].places())
                case ['int', out, n]:
                    values[out] = int(n)
                case ['unit', out]:
                    values[out] = None
                case ['struct', out, *sources]:
                    require(fn.types[int(out)] == record, 'unexpected record')
                    values[out] = Record([values[k] for k in sources])
                case ['borrow', out, 'mut' | 'shared', base, *steps]:
                    values[out] = place(base, steps)
                case ['assign', src, out]:
                    require(out not in values, 'local reassignment')
                    values[out] = values[src]
                case ['assign', src, base, *steps]:
                    store(place(base, steps), values[src])
                case ['intrinsic', out, 'replace', ref, src]:
                    values[out] = store(values[ref], values[src])
                case ['read', out, 'copy', src]:
                    values[out] = values[src]
                case ['read', out, 'copy', src, 'variant', tag, index]:
                    require(values[src][0] == tag, 'variant')
                    values[out] = values[src][1][int(index)]
                case ['read', out, 'copy', src, *steps]:
                    values[out] = place(src, steps).read()
                case ['variant', out, tag, *sources]:
                    values[out] = (tag, tuple(values[k] for k in sources))
                case ['tag-test-place', out, tag, src]:
                    values[out] = values[src][0] == tag
                case ['intrinsic', out, 'cast', src]:
                    require(fn.types[int(src)] == 5 and fn.types[int(out)] == 3, 'cast')
                    values[out] = values[src]
                case ['binary', out, symbol, left, right]:
                    result = OPS[symbol](values[left], values[right])
                    if type(result) is int:
                        require(0 <= result < (1 << {3: 63, 4: 64}[fn.types[int(out)]]), 'range')
                    values[out] = result
                case ['call', out, child, *arguments]:
                    inputs = [values[k] for k in arguments]
                    values[out] = invoke(int(child), inputs, stack + (number,), here, watch)
                case ['drop', src]:
                    del values[src]
                case ['return', src]:
                    result = values[src]
                    if isinstance(result, Ref):
                        if choice is not None and number == summary.function:
                            # Use the input loans captured at the call, even though
                            # the helper dropped the parameter locals before return.
                            require(args[2] in (0, 1), 'unknown selector')
                            selected = args[choice[bool(args[2])]]
                            origins = frozenset(selected.places())
                        require((result.root, result.index) in origins, 'unknown result loan')
                        return Ref(result.root, result.index, origins)
                    return result
                case _:
                    raise Unknown(f'unsupported {here} {op}')
        raise Unknown('missing return')

    [start] = [i for i, f in enumerate(functions) if f.name == entry and f.count == 0]
    require(start != target, 'selector must name a call')
    output = invoke(start, [])
    require(calls, 'no selected call')
    return output, calls


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ir', type=Path)
    parser.add_argument('entry')
    parser.add_argument('target', type=int, help='zero-based IR function number')
    parser.add_argument('policy', choices=['zero', 'all', 'bucket', 'change'])
    parser.add_argument('--choose', type=int, metavar='FUNCTION',
                        help='derive and verify conditional origins for this helper')
    args = parser.parse_args()
    try:
        text = args.ir.read_text()
        summary = loans.derive(parse(text)[1], args.choose) if args.choose is not None else None
        output, calls = replay(text, args.entry, args.target, args.policy, summary=summary)
        print('returned', output)
        for call in calls:
            print(' > '.join(call.path), '->', f'f{args.target}', call.inputs, call.verdict(args.policy))
    except (Unknown, LookupError, ValueError, TypeError, AttributeError, ArithmeticError, RecursionError) as e:
        parser.exit(2, f'unknown: {e}\n')
