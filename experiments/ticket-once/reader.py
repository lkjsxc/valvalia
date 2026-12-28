"""Advice over canonical, admitted valvalia IR from the pinned producer.

No imports from the generator. Numeric function, local and type indices
refer only to the current unit. Labels alone never establish an adapter.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re


class Unknown(Exception):
    pass


class Refused(Exception):
    pass


def require(test, why):
    if not test:
        raise Unknown(why)


@dataclass
class Function:
    number: int
    name: str
    arity: int
    result: int
    file: str
    locals: list = field(default_factory=list)
    names: list = field(default_factory=list)
    metadata: list = field(default_factory=list)
    ops: list = field(default_factory=list)


class Unit:
    def __init__(self, ir):
        self.functions = []
        self.types = []
        self.names = {}
        self.destructors = set()
        self._digests = {}
        files = []
        lines = iter(ir.splitlines())
        require(next(lines) == 'valvalia-ir 1', 'unsupported IR')
        for line in lines:
            if line.startswith('source '):
                files.append(line.split('"')[1])
            elif line.startswith('type '):
                self.types.append(line)
                if ' enum ' in line:
                    for variant in lines:
                        if variant == 'endtype':
                            break
                        self.types[-1] += ' ' + variant
            elif line.startswith('destructor '):
                self.destructors.add(int(line.split()[1]))
            elif line.startswith('fn '):
                header = re.fullmatch(r'fn "([^"]+)" (\d+) (\d+)(?: file (\d+))?(?: from [0-9]+)?', line)
                require(header, 'noncanonical function header')
                name, arity, result, file = header.groups()
                fn = Function(len(self.functions), name, int(arity), int(result), files[int(file or 0)])
                require(name not in self.names, 'ambiguous function label')
                self.functions.append(fn)
                self.names[name] = fn.number
                for row in lines:
                    if row == 'endfn':
                        break
                    if row.startswith('local '):
                        fn.locals.append(int(row.split()[-2]))
                        fn.names.append(row.split('"')[1])
                    elif row.startswith('@'):
                        fn.ops.append(tuple(row.split()))
                    else:
                        fn.metadata.append(row)
            elif not line.startswith('seal-members '):
                raise Unknown(f'unexpected unit row {line}')
        require(self.types[:5] == ['type "()" unit', 'type "bool" bool', 'type "i32" int 32 signed',
                                  'type "i64" int 64 signed', 'type "usize" int 64 unsigned'],
                'primitive types')

    def shape(self, t):
        # All supported library operands are finite trees. Do not normalize
        # arbitrary types or erase their representation or drop semantics.
        row = self.types[t]
        require(t not in self.destructors, 'adapter has a destructor')
        if t <= 4:
            return row.split('"')[1]
        if row == 'type "$std::prelude::Option<t2>" enum copy variant "None" variant "Some" "0" 2':
            return 'Option<i32>'
        if row == 'type "$std::range::Range<t2>" struct move "start" 2 "end" 2':
            return 'Range<i32>'
        ref = re.fullmatch(r'type "[^"]+" ref (mut|shared) (\d+)', row)
        if ref:
            return ref[1] + ' ' + self.shape(int(ref[2]))
        take = re.fullmatch(r'type "\$std::iter::Take<t(\d+)>" struct move "iterator" \1 "remaining" 4', row)
        if take:
            return 'Take<' + self.shape(int(take[1])) + '>'
        pred = re.fullmatch(r'type "\$closure:[^"]+" struct move "capture0" (\d+)', row)
        if pred:
            return 'Closure<' + self.shape(int(pred[1])) + '>'
        filt = re.fullmatch(r'type "\$std::iter::Filter<t(\d+),t(\d+)>" struct move "iterator" \1 "predicate" \2', row)
        if filt:
            return 'Filter<' + self.shape(int(filt[1])) + ',' + self.shape(int(filt[2])) + '>'
        raise Unknown(f'unsupported library type {row}')

    def fingerprint(self, number):
        """Bind the entire library path, through helpers and Iterator::next.

        Compare relocated call targets by content. A filter's user callback
        is the boundary whose invocations are being counted.
        """
        if number in self._digests:
            return self._digests[number]
        f = self.functions[number]
        if f.name.startswith('$closure:'):
            return 'callback'
        label = f.name.split('<')[0].split('$origin_')[0]
        require(label.startswith(('$std::range::', '$std::iter::')), f'non-library call #{number}')
        origin = re.match(r'.*?\$origin_([0-9a-f]+)\$f', f.name.split('<')[0])
        identity = bytes.fromhex(origin[1]).decode() if origin else label
        body = [f.file, identity, f.arity, self.shape(f.result),
                [self.shape(t) for t in f.locals], *f.metadata]
        for _, op, *args in f.ops:
            if op == 'call':
                args[1] = self.fingerprint(int(args[1]))
            body.append([op, *args])
        digest = sha256(json.dumps(body, separators=(',', ':')).encode()).hexdigest()
        self._digests[number] = digest
        return digest

    def role(self, number):
        digest = self.fingerprint(number)
        require(digest in ROLES, f'unrecognized body or callees of #{number}')
        return ROLES[digest]


ROLES = {digest: role for role, digests in
         json.loads(Path(__file__).with_name('library.json').read_text()).items()
         for digest in digests}


@dataclass
class Stage:
    kind: str
    # None means unknown length. Filter demand is kept separately from output.
    length: int | None
    demand: int | None = None


class Infeasible(Exception):
    """A literal length rules out this occupancy."""


TICKET = ('parameter', 0)
ITEM = object()
ANSWER = object()


class PathCheck:
    def __init__(self, unit, claim, occupied):
        self.unit = unit
        self.fn = unit.functions[unit.names[claim.name]]
        self.values = {str(i): ('parameter', i) for i in range(self.fn.arity)}
        self.occupied = occupied
        self.predicate = None
        self.arguments = [ITEM, TICKET]
        self.calls = []
        self.events = []
        self.stage = None
        self.cursor = None
        if claim.predicate is not None:
            self.predicate = unit.names[claim.predicate]
            require(self.fn.arity, 'missing ticket parameter')
            t = self.fn.locals[0]
            require(' struct consume ' in unit.types[t], 'first input must be linear')
            require(unit.types[self.fn.result] ==
                    f'type "$std::prelude::Result<t1,t{t}>" enum move variant "Ok" "0" 1 variant "Err" "0" {t}',
                    'need Result<bool, original ticket type>')
            inputs = [2, t]
            if claim.context:
                index = self.fn.names[:self.fn.arity].index(claim.context)
                context = self.fn.locals[index]
                require(' ref shared ' in unit.types[context], 'expected a shared context')
                self.arguments.append(('parameter', index))
                inputs.append(context)
            pred = unit.functions[self.predicate]
            require(pred.locals[:pred.arity] == inputs and pred.result == 1, 'predicate signature')
        require(not self.fn.metadata, 'extra contracts on operation')

    def call(self, site, number, args):
        f = self.unit.functions[number]
        if number == self.predicate:
            if not self.occupied or args != self.arguments:
                raise Refused(f'{site} wrong item, ticket or context at predicate #{number}')
            self.events.append('predicate')
            self.calls.append(f'predicate#{number}{site}')
            return ANSWER
        if self.predicate is not None and TICKET in args:
            raise Refused(f'{site} ticket passed to #{number} instead of the predicate or Err')
        if f.name.split('$origin_')[0].split('::')[-1] == 'take' and f.file != 'library/iter.vva':
            raise Refused(f'{site} unrelated take #{number} in {f.file}')
        role = self.unit.role(number)
        self.calls.append(f'{role}#{number}{site}')
        if role == 'range':
            require(self.cursor is None, 'multiple sources')
            start, end = args
            length = max(0, end - start) if all(isinstance(x, int) for x in args) else None
            self.cursor = Stage('range', length)
            return self.cursor
        src = args[0]
        require(isinstance(src, Stage), 'unknown iterator origin')
        if role == 'advance_cursor':
            require(src is self.cursor and self.stage is None, 'prior cursor pull')
            if src.length is not None:
                src.length = max(0, src.length - 1)
            return object()  # May be discarded, never substituted for a delivered item.
        if role == 'take':
            require(self.stage is None, 'multiple takes')
            limit = args[1]
            require(isinstance(limit, int), 'dynamic take bound')
            length = min(limit, src.length) if src.length is not None else (0 if limit == 0 else None)
            if self.predicate is not None:
                require(src is self.cursor, 'adapter between range and take')
                if length is not None and length > 1:
                    raise Refused(f'{site} complete traversal needs {length} predicate calls')
                require(length is not None or limit <= 1, 'cannot bound a dynamic range by one')
                if length is not None and bool(length) != self.occupied:
                    raise Infeasible
            # A positive downstream take cannot bound how many inputs a
            # filter will reject while searching for its first output.
            self.stage = Stage('take', length, src.demand if limit else 0)
            return self.stage
        if role == 'filter':
            require(self.predicate is None and src.kind in ('take', 'range'), 'unsupported filter')
            return Stage('filter', None, src.length)
        if role == 'count':
            require(self.predicate is None and src.demand is not None, 'unresolved filter demand')
            if src.demand > 1:
                raise Refused(f'{site} filter may inspect {src.demand} inputs before downstream take stops')
            self.events.append(f'filter bound {src.demand}')
            return object()
        require(self.predicate is not None and role == 'next' and src is self.stage, 'unrecognized pull')
        if self.occupied and not self.events:
            self.events.append('item')
            return (1, ITEM)
        self.events.append('end')
        return (0, None)

    def run(self):
        # Evaluate only tag branches. Never treat an unknown test as false.
        active, parents = True, []
        v = self.values
        for site, op, *a in self.fn.ops:
            if op == 'if':
                parents.append(active)
                if active:
                    require(type(v[a[0]]) is bool, f'{site} non-tag condition')
                    active = v[a[0]]
                continue
            if op == 'else':
                active = parents[-1] and not active
                continue
            if op == 'end':
                active = parents.pop()
                continue
            if not active:
                continue
            if op == 'return':
                if self.predicate is None:
                    require(len(self.events) == 1, 'expected one filter traversal')
                else:
                    expected = ['item', 'predicate', 'end'] if self.occupied else ['end']
                    if self.events != expected:
                        raise Refused(f'{site} expected {expected}, saw {self.events}')
                    if v[a[0]] != ((0, ANSWER) if self.occupied else (1, TICKET)):
                        raise Refused(f'{site} expected original predicate result or unused ticket')
                return ' '.join(self.events)
            if op == 'drop' and len(a) == 1:
                v.pop(a[0], None)
            elif op == 'int':
                v[a[0]] = int(a[1])
            elif op == 'unit':
                v[a[0]] = None
            elif op == 'struct':
                require(self.stage is None or self.predicate is None, 'unmodeled aggregate')
                require(self.fn.locals[int(a[0])] not in self.unit.destructors, 'unmodeled cleanup')
                v[a[0]] = object()
            elif op == 'assign' and len(a) == 2:
                v[a[1]] = v[a[0]]
            elif op == 'borrow' and len(a) == 3:
                require(a[1] == 'mut', 'unsupported loan')
                if self.predicate is not None:
                    require(isinstance(v[a[2]], Stage), 'mutable loan outside the cursor')
                v[a[0]] = v[a[2]]
            elif op == 'read':
                value = v[a[2]]
                if a[3:]:
                    require(a[3:] == ['variant', '1', '0'] and value == (1, ITEM), 'unexpected projection')
                    value = ITEM
                v[a[0]] = value
            elif op == 'tag-test-place' and len(a) == 3:
                value = v[a[2]]
                require(value in ((1, ITEM), (0, None)), 'unknown tag origin')
                v[a[0]] = value[0] == int(a[1])
            elif op == 'variant' and len(a) == 3:
                v[a[0]] = (int(a[1]), v[a[2]])
            elif op == 'call':
                v[a[0]] = self.call(site, int(a[1]), [v[k] for k in a[2:]])
            elif op == 'intrinsic' and a[1] == '"assert"':
                require(v[a[2]] == 1, f'{site} assertion not established')
                v[a[0]] = None
            elif self.predicate is None and (op == 'binary' or (op == 'intrinsic' and a[1] == '"cast"')):
                v[a[0]] = object()  # Result encoding has no bearing on callback demand.
            else:
                raise Unknown(f'{site} unsupported {op}')
        raise Unknown('no supported return')


def audit(unit, claim):
    paths = []
    try:
        for occupied in ([False, True] if claim.predicate else [False]):
            path = PathCheck(unit, claim, occupied)
            try:
                outcome = path.run()
            except Infeasible:
                continue
            paths.append(f"{outcome} ({' '.join(path.calls)})")
        require(paths, 'no feasible occupancy')
        return 'accepted', ' / '.join(paths)
    except Refused as e:
        return 'refused', f"{e} ({' '.join(path.calls)})"
    except (Unknown, KeyError, ValueError, IndexError, RecursionError) as e:
        return 'unknown', str(e)
