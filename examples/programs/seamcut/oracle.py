"""Independent answers for small and large images."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pgm(a):
    return f'P2\n{len(a[0])} {len(a)}\n255\n' + ''.join(f'{v}\n' for row in a for v in row)


def cases(stage):
    yield 'one', 'copy\n' + (HERE / 'fixtures/one.pgm').read_text(), pgm([[7]])
    yield 'spaces', 'copy\nP2#c\r2\v2\f255 000 42 # hi\r\n8\t255#end', pgm([[0, 42], [8, 255]])
    for tag, offset, s in [
        ('magic', 0, ''), ('magic', 1, ' P5'), ('magic', 0, 'P20'),
        ('side', 3, 'P2 0 1 255'), ('side', 5, 'P2 1 4097'),
        ('area', 8, 'P2 4096 65'), ('maximum', 7, 'P2 2 3 15'),
        ('missing', 9, 'P2 1 2 #x'), ('missing', 12, 'P2 1 2 255 1'),
        ('digit', 11, 'P2 1 1 255 -1'), ('digit', 13, 'P2 1 1 255 25x'),
        ('overflow', 22, 'P2 18446744073709551616'),
        ('sample', 11, 'P2 1 1 255 256'), ('extra', 13, 'P2 1 1 255 0 1'),
    ]:
        yield tag, 'copy\n' + s, f'error {tag} {offset}\n'
    if stage >= 2:
        for i, a in enumerate(scenes()):
            yield f'cost-{i}', 'cost\n' + pgm(a), grid(costs(a))


    if stage >= 3:
        for i, a in enumerate(paths()):
            yield f"path-{i}", "path\n" + pgm(a), describe(best(a))


    if stage >= 4:
        for i, a in enumerate(paths()):
            s = state(a)
            if len(a[0]) > 1:
                erase(s, best(a)[1])
            answer = inspect(s) if len(a[0]) > 1 else "error last 0\n"
            yield f"cut-{i}", "cut\n" + pgm(a), answer


    if stage >= 5:
        yield from protection()


    if stage >= 6:
        yield from repeated()


def scenes():
    yield [[255]]
    yield [[0, 13, 155, 254, 255]]
    yield [[255], [123], [0]]
    yield [[0, 0, 0], [0, 255, 0], [0, 0, 0]]
    yield [[0, 255], [255, 0]]
    yield [[0, 0, 0], [0, 1, 1], [2, 0, 1]]


def grid(a):
    return ''.join(' '.join(map(str, row)) + '\n' for row in a)


def costs(a):
    def axis(row):
        return [abs(r-l) for l, r in zip(row[:1]+row[:-1], row[1:]+row[-1:])]
    vertical = list(zip(*map(axis, zip(*a))))
    return [[x+y for x, y in zip(axis(row), dy)] for row, dy in zip(a, vertical)]


def paths():
    yield from scenes()
    yield [[0, 0, 0], [0, 0, 0], [1, 1, 0]]  # greedy 000 costs 2, optimum 122 costs 1
    yield [[8]*5 for _ in range(5)]


def best(a, mask=None, horizontal=False):
    c = costs(a)
    if mask is None:
        mask = [[0]*len(a[0]) for _ in a]
    w, h = len(a[0]), len(a)
    if horizontal:
        w, h = h, w
    options = [(0, ())]
    for y in range(h):
        step = []
        for x in range(w):
            i, j = (x, y) if horizontal else (y, x)
            if mask[i][j]:
                continue
            choices = [(v+c[i][j], (x,)+p) for v, p in options if not p or abs(x-p[0]) <= 1]
            if choices:
                step.extend(choices if max(w, h) <= 5 else [min(choices)])
        options = step
    if options:
        v, p = min(options)
        return v, p[::-1]


def describe(answer):
    if answer is None:
        return 'impossible\n'
    cost, path = answer
    return f'path {cost} ' + ' '.join(map(str, path)) + '\n'


def state(a, mask=None):
    return [[(x, y, v, mask[y][x] if mask else 0) for x, v in enumerate(row)]
            for y, row in enumerate(a)]


def field(s, k=2):
    return [[p[k] for p in row] for row in s]


def erase(s, path):
    return [r.pop(x) for r, x in zip(s, path)]


def inspect(s):
    a = field(s)
    return pgm(a) + ''.join(f'# pixel {x} {y} {m} {c}\n'
                            for row, cc in zip(s, costs(a))
                            for (x, y, _, m), c in zip(row, cc))


def protection():
    a = [[1, 8, 0], [3, 0, 1], [6, 0, 8]]
    for i, m in enumerate([[[0, 255, 255], [255, 0, 255], [255, 255, 0]],
                           [[0]*3, [255]*3, [0]*3],
                           [[0, 255, 255], [255, 255, 0], [0]*3],
                           [[255, 255, 0]]*3, [[255]*3]*3]):
        data = pgm(a) + pgm(m)
        answer = best(a, m)
        yield f'passage-{i}', 'path+\n'+data, describe(answer)
        s = state(a, m)
        if answer:
            erase(s, answer[1])
        yield f'protect-{i}', 'cut+\n'+data, ('' if answer else 'impossible\n') + inspect(s)
    yield 'shape', 'cut+\n'+pgm(a)+pgm([[0]]), 'error shape 0\n'
    yield 'mask', 'cut+\n'+pgm(a)+pgm([[0]*3, [0, 0, 128], [0]*3]), 'error mask 5\n'


def save(s, original, log, blocked=False):
    w, h = original
    status = 'impossible' if blocked else 'ok'
    out = pgm(field(s)) + f'# seamcut 1 {w} {h} {len(log)} {status}\n'
    for width, height, cost, drops in log:
        out += f'# cut {width} {height} {cost} {len(drops)}\n'
        out += ''.join(f'# drop {col} {x} {y} {v}\n' for col, (x, y, v, _) in drops)
    return out + ''.join(f'# keep {x} {y} {m}\n' for row in s for x, y, _, m in row)


def edit(a, mask, plan):
    s = state(a, mask)
    original = (len(a[0]), len(a))
    log = []
    for token in plan.split():
        while len(s[0]) > int(token):
            result = best(field(s), field(s, 3))
            if not result:
                return save(s, original, log, True)
            cost, path = result
            width, height = len(s[0]), len(s)
            drops = list(zip(path, erase(s, path)))
            log.append((width, height, cost, drops))
    return save(s, original, log)


def subject():
    a = [[5, 5, 5, 5, 5], [5, 5, 255, 5, 5], [5, 5, 240, 5, 5], [5]*5]
    m = [[0]*5, [0, 0, 255, 0, 0], [0, 0, 255, 0, 0], [0]*5]
    return a, m


def repeated():
    a, m = subject()
    data = pgm(a) + pgm(m)
    for plan in ['2', '4 3 2', '5', '1']:
        yield 'repeat-'+plan, 'resize '+plan+'+\n'+data, edit(a, m, plan)
    b = [[255, 255, 0, 255, 255]]*4
    yield 'partial', 'resize 1+\n'+pgm(a)+pgm(b), edit(a, b, '1')
    for bad, i in [('0', 0), ('6', 0), ('3 4', 1), ('2x', 0)]:
        yield 'bad-'+bad, 'resize '+bad+'\n'+pgm(a), f'error target {i}\n'
