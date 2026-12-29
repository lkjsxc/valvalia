"""Independent tiny shop, with one signed token per printed label."""
from copy import deepcopy
from pathlib import Path

FIXTURES = Path(__file__).with_name('fixtures')


def name(s):
    if not 1 <= len(s) <= 16 or not s.replace('_', 'a').isalnum():
        raise ValueError('name')
    return s


def number(s, maximum=10**12):
    if not s.isdigit() or len(s.lstrip('0')) > 15 or int(s.lstrip('0') or '0') > maximum:
        raise ValueError('number')
    return int(s.lstrip('0') or '0')


def groups(seq):
    start = 0
    for i in range(1, len(seq)):
        m, x, d = seq[i-1]
        if seq[i] != (m, x + (1 if d == '+' else -1), d):
            yield start, i
            start = i
    if seq:
        yield start, len(seq)


def runs(seq):
    return sum(1 for _ in groups(seq))


def part(label, start, seq):
    master, _, direction = seq[0]
    lo, hi = sorted((seq[0][1], seq[-1][1]))
    return f'{label}@{start}-{start+len(seq)}={master}@{lo}-{hi+1}{direction}'


def bounds(a, b, n):
    x, y = number(a, 128*10**12), number(b, 128*10**12)
    if not x < y <= n:
        raise ValueError('range')
    return x, y


class Shop:
    def __init__(self):
        self.masters = {}
        self.rolls = {}
        self.boxes = {}
        self.scrap = {}
        self.used = set()
        self.count = 0
        self.revision = 0

    def live(self, key):
        if key not in self.rolls:
            raise ValueError("consumed" if key in self.used else "unknown")
        return self.rolls[key]

    def locate(self, kind, key):
        if kind == 'roll':
            return 'roll:' + key, self.live(name(key))
        if kind == 'box':
            if name(key) in self.boxes:
                return 'box:' + key, self.boxes[key]
        elif kind == 'scrap':
            i = number(key)
            if i in self.scrap:
                reason, seq = self.scrap[i]
                return f'scrap:{i}:{reason}', seq
        else:
            raise ValueError('kind')
        raise ValueError('unknown')

    def destinations(self):
        for key in self.rolls:
            yield self.locate('roll', key)
        for key in self.boxes:
            yield self.locate('box', key)
        for i in self.scrap:
            yield self.locate('scrap', str(i))

    def find(self, key, x, y):
        # Invert individual labels, then walk positions in the affected interval.
        slots = {}
        totals = {'stock': 0, 'scrap': 0}
        for label, seq in self.destinations():
            for i, (master, pos, d) in enumerate(seq):
                if master == key and x <= pos < y:
                    assert pos not in slots
                    slots[pos] = label, seq, i, d
        result = ['find']
        pos = x
        while pos < y:
            label, seq, index, sign = slots[pos]
            step = 1 if sign == '+' else -1
            n = 1
            while pos + n < y:
                target, _, j, direction = slots[pos + n]
                if (target, j, direction) != (label, index + step*n, sign):
                    break
                n += 1
            start = min(index, index + step*(n-1))
            fragment = seq[start:start+n]
            targets = list(range(pos, pos+n))[::step]
            assert fragment == [(key, z, sign) for z in targets]
            result.append(part(label, start, fragment))
            bucket = label if label.startswith('box:') else ('stock' if label.startswith('roll:') else 'scrap')
            totals[bucket] = totals.get(bucket, 0) + n
            pos += n
        assert sum(totals.values()) == y-x
        return ' '.join(result + [f'{k}={v}' for k,v in totals.items()])

    def execute(self, line, words):
        match words:
            case ['new', raw, n]:
                key = name(raw)
                length = number(n)
                if not length:
                    raise ValueError('length')
                if key in self.used:
                    raise ValueError('used')
                if self.count >= 128:
                    raise ValueError('runs')
                self.masters[key] = length
                self.used.add(key)
                if length <= 1024:
                    self.rolls[key] = [(key, i, '+') for i in range(length)]
                self.count += 1
            case ['cut', old, n, a, b]:
                key, at, a, b = name(old), number(n, 128*10**12), name(a), name(b)
                seq = self.live(key)
                if not 0 < at < len(seq):
                    raise ValueError('range')
                if a == b or self.used.intersection([a, b]):
                    raise ValueError('used')
                extra = runs(seq[:at]) + runs(seq[at:]) - runs(seq)
                if self.count + extra > 128:
                    raise ValueError('runs')
                del self.rolls[key]
                self.rolls[a], self.rolls[b] = seq[:at], seq[at:]
                self.used.update([a, b])
                self.count += extra
            case ['rewind', old, new]:
                old, new = name(old), name(new)
                seq = self.live(old)
                if new in self.used:
                    raise ValueError('used')
                del self.rolls[old]
                self.rolls[new] = [(m, i, '-' if d == '+' else '+') for m, i, d in reversed(seq)]
                self.used.add(new)
            case ['splice', a, b, new]:
                a, b, new = name(a), name(b), name(new)
                left, right = self.live(a), self.live(b)
                if a == b:
                    raise ValueError('same')
                if new in self.used:
                    raise ValueError('used')
                self.rolls[new] = left + right
                self.count += runs(left + right) - runs(left) - runs(right)
                del self.rolls[a], self.rolls[b]
                self.used.add(new)
            case ['?runs', key]:
                return f'runs {runs(self.live(name(key)))}'
            case ['pack' | 'scrap' as op, raw, target]:
                key, target = name(raw), name(target)
                seq = self.live(key)
                del self.rolls[key]
                if op == 'pack':
                    prior = self.boxes.setdefault(target, [])
                    self.count += runs(prior + seq) - runs(prior) - runs(seq)
                    prior.extend(seq)
                else:
                    self.scrap[line] = target, seq
            case ['?size', kind, key]:
                label, seq = self.locate(kind, key)
                return f'{label} {len(seq)}'
            case ['?account']:
                stock = sum(map(len, self.rolls.values()))
                packed = sum(map(len, self.boxes.values()))
                scrap = sum(len(seq) for _, seq in self.scrap.values())
                assert stock + packed + scrap == sum(self.masters.values())
                return f'stock {stock} packed {packed} scrap {scrap}'
            case ['?back', kind, key, a, b]:
                label, seq = self.locate(kind, key)
                x, y = bounds(a, b, len(seq))
                view = seq[x:y]
                return 'back ' + ' '.join(part(label, x+i, view[i:j]) for i,j in groups(view))
            case ['?find', raw, a, b]:
                key = name(raw)
                if key not in self.masters:
                    raise ValueError('unknown')
                x, y = bounds(a, b, self.masters[key])
                return self.find(key, x, y)
            case ['?audit']:
                seen = sorted((k, i) for _,seq in self.destinations() for k,i,_ in seq)
                assert seen == sorted((k,i) for k,n in self.masters.items() for i in range(n))
                n = sum(runs(seq) for _,seq in self.destinations())
                assert n == self.count
                return f'audit {n} {len(seen)}'
            case ['?compare', m, a, b, w]:
                if name(m) not in self.masters:
                    raise ValueError('unknown')
                x, y = bounds(a, b, self.masters[m])
                width = number(w)
                if not 1 <= width <= 32:
                    raise ValueError('width')
                hit = sum('@' in token for token in self.find(m, x, y).split())
                size = 16*len(self.masters) + 25*(len(self.used)+len(self.boxes)) + 33*len(self.scrap) + self.count*82
                pages = 2*((hit+width-1)//width)
                return f'scan {self.count} index {hit} copy {2*size} share {size} pages {pages}'
            case ['?ends', raw]:
                seq = self.live(name(raw))
                a, x, _ = seq[0]
                b, y, _ = seq[-1]
                return f'ends {len(seq)} {a} {x} {b} {y}'
            case ['?master', raw]:
                key = name(raw)
                if key not in self.masters:
                    raise ValueError('unknown')
                return f'master {key} {self.masters[key]}'
            case _:
                raise ValueError('syntax')
        self.revision += 1
        return f'ok {self.revision}'


class Reader:
    def __init__(self, shop, line, row):
        _, slot, width, way, *rest = row
        self.slot = number(slot)
        if self.slot > 1:
            raise ValueError('slot')
        self.width = number(width)
        if not 1 <= self.width <= 32:
            raise ValueError('width')
        if (way, len(row)) not in [('back', 8), ('find', 7)]:
            raise ValueError('syntax')
        self.reader = line
        self.version = shop.revision
        text = shop.execute(line, ['?' + way] + rest)
        self.parts = [s for s in text.split() if '@' in s]
        self.position = number(rest[-2], 128*10**12)

    def page(self):
        chunks = self.parts[:self.width]
        del self.parts[:self.width]
        begin = self.position
        for chunk in chunks:
            bounds = chunk.split('=')[0].split('@')[1]
            x, y = map(int, bounds.split('-'))
            self.position += y-x
        token = self.position if self.parts else 'end'
        return (f'page {self.slot}/{self.reader}@{self.version}:{begin}->{token} '
                + ' '.join(chunks))


class Session:
    def __init__(self):
        self.shop = Shop()
        self.active = {}
        self.round_id = 0
        self.held = False
        self.draft = None
        self.failed = 0

    def round(self, mode, order, action):
        if mode not in ('serial', 'paired'):
            raise ValueError('mode')
        if order not in ('normal', 'reverse'):
            raise ValueError('order')
        faults = {'request': 'request', 'slot': 'slot', 'reader': 'reader',
                  'revision': 'revision', 'position': 'position', 'advance': 'content',
                  'direction': 'content', 'omit': 'empty'}
        if action not in faults and action not in ('serve', 'hold', 'late'):
            raise ValueError('action')
        self.round_id += 1
        prefix = f'round {self.round_id} '
        if action == 'hold':
            if self.held:
                return prefix + 'reject full'
            self.held = True
            return prefix + 'held'
        if action == 'late':
            reason = 'request' if self.held else 'absent'
            self.held = False
            return prefix + 'reject ' + reason
        if action in faults:
            if 1 in self.active or action in ('request', 'slot'):
                return prefix + 'reject ' + faults[action]
            if action != 'omit':
                return prefix + 'reject idle'
        pages = []
        for s in (0, 1):
            if s in self.active:
                r = self.active[s]
                pages.append(self.execute(0, ['?next', str(s), str(r.reader), str(r.position)]))
            else:
                pages.append(f'idle {s}')
        return prefix + ' | '.join(pages + [self.execute(0, ['?pins'])])

    def execute(self, i, words):
        if words == ['commit']:
            if self.draft is None:
                raise ValueError('batch')
            draft, self.draft = self.draft, None
            revision = self.shop.revision
            if self.failed:
                return f'rollback {self.failed} {revision}'
            if draft.revision == revision:
                raise ValueError('empty')
            draft.revision = revision + 1
            self.shop = draft
            return f'ok {draft.revision}'
        if self.draft is not None:
            if self.failed:
                return 'skip'
            try:
                if words and words[0].startswith('?'):
                    raise ValueError('syntax')
                self.draft.execute(i, words)
                return 'staged'
            except ValueError:
                self.failed = i
                raise
        if words == ['begin']:
            self.draft = deepcopy(self.shop)
            self.failed = 0
            return f'begin {self.shop.revision}'
        if len(words) == 4 and words[0] == '?round':
            return self.round(*words[1:])
        if words == ['?pins']:
            if not self.active:
                return 'pins'
            v = next(iter(self.active.values())).version
            return f'pins {v}={len(self.active)}'
        if len(words) >= 4 and words[0] == '?open':
            r = Reader(self.shop, i, words)
            if r.slot in self.active:
                raise ValueError('busy')
            if any(q.version != r.version for q in self.active.values()):
                raise ValueError('retained')
            result = r.page()
            if r.parts:
                self.active[r.slot] = r
            return result
        if len(words) == 4 and words[0] in ('?next', '?cancel'):
            slot, reader, pos = number(words[1]), number(words[2]), number(words[3], 128*10**12)
            if slot > 1:
                raise ValueError('slot')
            r = self.active.get(slot)
            if not r or (reader, pos) != (r.reader, r.position):
                raise ValueError('stale')
            if words[0] == '?cancel':
                del self.active[slot]
                return f'cancel {slot}/{reader}@{r.version}'
            result = r.page()
            if not r.parts:
                del self.active[slot]
            return result
        return self.shop.execute(i, words)


def expected(log):
    for case in ('huge', 'wide'):
        if log == fixture(case):
            return (FIXTURES / f'{case}.out').read_text()
    shop = Session()
    rows = log.splitlines()
    if rows and rows[0] == '+':
        rows.pop(0)
    results = []
    commands = queries = 0
    for line, row in enumerate(rows, 1):
        if row.strip().startswith('?'):
            queries += 1
        else:
            commands += 1
        if queries > 2048 or commands > 256:
            results.append(f'{line} error records')
            break
        try:
            answer = shop.execute(line, row.split())
        except ValueError as error:
            answer = f'error {error}'
        results.append(f'{line} {answer}')
    if shop.draft is not None:
        results.append('error uncommitted')
    return ''.join(r + '\n' for r in results) + '.\n'


def fixture(stem):
    return (FIXTURES / f'{stem}.txt').read_text().removesuffix('.\n')


def logs(stage):
    yield fixture('manifest')
    yield '+\n' + fixture('manifest')
    yield 'new A 1000000000000\n?master A\n\nnew B -1\n'
    if stage >= 2:
        yield fixture('cuts')
    if stage >= 3:
        yield fixture('rewind')
    if stage >= 4:
        yield fixture('splice')
    if stage >= 5:
        yield fixture('packing')
    if stage >= 6:
        yield fixture('back')
    if stage >= 7:
        yield fixture('reversed')
        yield fixture('recall')
        yield from tiny()
    if stage >= 8:
        yield fixture('huge')
        for stem in ['splice','recall','packing']:
            yield ''.join(row + '\n?audit\n' for row in fixture(stem).splitlines()
                          if not row.startswith('?'))
    if stage >= 9:
        yield fixture('batch')
        yield 'commit\nbegin\ncommit\nbegin\nnew A 1\n'
    if stage >= 10:
        yield fixture('readers')
        for a, b in [(0, 1), (1, 0)]:
            yield (fixture('pair') + f'?next {a} {6+a} 2\n?next {a} {6+a} 4\n?pins\n'
                   f'?next {b} {6+b} 2\n?next {b} {6+b} 4\n?pins\n')
    if stage >= 11:
        yield fixture('cost')
        yield fixture('wide')
    if stage >= 12:
        # Runtime refusals after type checking. A fresh input is still usable.
        yield ('new A 1\nnew B 1\nsplice A B C\nsplice A B D\npack C X\n'
               '?open 0 1 back box X 0 2\n?next 0 6 1\n?next 0 6 1\n')
    if stage >= 13:
        for stem in ('rounds','reuse','idle'):
            log = fixture(stem)
            for policy in ('paired', 'serial'):
                normal = log.replace('paired', policy)
                reverse = normal.replace(' normal ', ' reverse ')
                if expected(normal) != expected(reverse):
                    raise ValueError('oracle changed with schedule')
                yield normal
                yield reverse


def moves():
    # Up to renaming, all single operations on the two original rolls.
    for key, length in [('A', 2), ('B', 1)]:
        for point in range(1, length):
            yield f'cut {key} {point} L R'
        yield f'rewind {key} Z'
        for other in ('A', 'B'):
            if key != other:
                yield f'splice {key} {other} Z'
        yield f'pack {key} P'
        yield f'scrap {key} torn'


def tiny():
    base = 'new A 2\nnew B 1\n'
    for move in moves():
        log = base + move + '\n'
        shop = Shop()
        for i, row in enumerate(log.splitlines(), 1):
            shop.execute(i, row.split())
        legal = log
        for label, seq in shop.destinations():
            kind, key, *_ = label.split(':')
            for i in range(len(seq)):
                for j in range(i+1, len(seq)+1):
                    log += f'?back {kind} {key} {i} {j}\n'
        for m, n in shop.masters.items():
            for i in range(n):
                for j in range(i+1, n+1):
                    log += f'?find {m} {i} {j}\n'
        yield log
        yield legal + 'new A 1\n' + log[len(legal):]


def limits():
    """The full inventory can still be cut at an existing seam."""
    yield ''.join(f'new R{i} 1\n' for i in range(129)) + '?account\n'
    yield 'bad\n' * 257
    yield '?master A\n' * 2049
    stock = 'new A 2\nnew B 1\nsplice A B C\n'
    stock += ''.join(f'new R{i} 1\n' for i in range(126))
    yield stock + 'cut C 1 L R\ncut C 2 L R\n?ends L\n?ends R\n?account\n'
