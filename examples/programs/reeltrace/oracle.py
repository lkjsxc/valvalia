"""Independent tiny shop, with one signed token per printed label."""
from pathlib import Path

FIXTURES = Path(__file__).with_name('fixtures')


def name(s):
    if not 1 <= len(s) <= 16 or not s.replace('_', 'a').isalnum():
        raise ValueError('name')
    return s


def number(s):
    if not s.isdigit() or len(s.lstrip('0')) > 13 or int(s.lstrip('0') or '0') > 10**12:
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
    x, y = number(a), number(b)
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
                key, at, a, b = name(old), number(n), name(a), name(b)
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


def expected(log):
    shop = Shop()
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
    return '\n'.join(results) + '\n.\n'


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
