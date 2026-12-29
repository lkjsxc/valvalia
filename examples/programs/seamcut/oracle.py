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
    if stage >= 7:
        yield from recovery()
    if stage >= 8:
        yield from axes()
    if stage >= 9:
        yield from audits()
    if stage >= 10:
        yield from strip_cases()
        yield from routes()
    if stage >= 13:
        yield from archives()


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
    for width, height, cost, drops, axis in log:
        out += f'# cut {width} {height} {cost} {len(drops)} {axis}\n'
        out += ''.join(f'# drop {col} {x} {y} {v}\n' for col, (x, y, v, _) in drops)
    return out + ''.join(f'# keep {x} {y} {m}\n' for row in s for x, y, _, m in row)


def edit(a, mask, plan, mode=None):
    s = state(a, mask)
    original = (len(a[0]), len(a))
    log = []
    prefix = ''
    previous = None
    evaluations = entries = edges = 0

    def finish(blocked):
        header = prefix + f'work {evaluations} {entries} {edges}\n' if mode else ''
        return header + save(s, original, log, blocked)

    for token in plan.split():
        horizontal = token.startswith("h")
        n = int(token.removeprefix("h"))
        if horizontal != previous:
            evaluations += len(s)*len(s[0])
            previous = horizontal
        while (len(s) if horizontal else len(s[0])) > n:
            if mode and mode.startswith('measure-'):
                depth, span = (len(s[0]), len(s)) if horizontal else (len(s), len(s[0]))
                edges += 2*depth*min(4, span)
            if mode == 'traffic':
                sent, text = traffic(s, horizontal, len(log))
                edges += sent
                prefix += text
            if mode == 'strips':
                sent, text = table(s, horizontal)
                edges += sent
                prefix += text
            before = neighbors(s)
            entries += len(s)*len(s[0])
            result = best(field(s), field(s, 3), horizontal)
            if not result:
                return finish(True)
            cost, path = result
            width, height = len(s[0]), len(s)
            if horizontal:
                removed = [s[y][x] for x, y in enumerate(path)]
                s = [[s[y + (y >= path[x])][x] for x in range(width)] for y in range(height-1)]
                width, height = height, width
            else:
                removed = erase(s, path)
            drops = list(zip(path, removed))
            log.append((width, height, cost, drops, 'H' if horizontal else 'V'))
            if mode:
                after = neighbors(s)
                changed = sum(before[key] != value for key, value in after.items())
                if mode.endswith('full'):
                    changed = len(after)
                evaluations += changed
                if mode == "traffic" or mode.startswith("measure-"):
                    continue
                c = costs(field(s))
                if horizontal:
                    c = list(zip(*c))
                prefix += f'grid {log[-1][-1]} {width-1} {height} {changed}\n'+grid(c)
    return finish(False)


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


def replay(archive, count):
    picture, header, *body = archive.split('# ')
    _, w, h, _, *samples = picture.split()
    w, h = int(w), int(h)
    _, _, ow, oh, n, _ = header.split()
    records = iter(body)
    log = []
    for _ in range(int(n)):
        _, width, height, cost, length, axis = next(records).split()
        drops = []
        for _ in range(int(length)):
            col, x, y, value = map(int, next(records).split()[1:])
            drops.append((col, (x, y, value, 0)))
        log.append((int(width), int(height), int(cost), drops, axis))
    pixels = []
    for sample in samples:
        x, y, mask = map(int, next(records).split()[1:])
        pixels.append((x, y, int(sample), mask))
    s = [pixels[i:i+w] for i in range(0, w*h, w)]
    for _ in range(count):
        _, _, _, drops, axis = log.pop()
        if axis == 'H':
            s = list(map(list, zip(*s)))
        for row, (col, pixel) in zip(s, drops):
            row.insert(col, pixel)
        if axis == 'H':
            s = list(map(list, zip(*s)))
    return save(s, (int(ow), int(oh)), log)


def recovery():
    a, m = subject()
    archive = edit(a, m, '2')
    for n in range(4):
        result = replay(archive, n)
        if n == 3:
            assert result == save(state(a, m), (5, 4), [])
        yield f'undo-{n}', f'resume {n}\n'+archive, result
    yield 'recut', 'resume 1 2\n'+archive, archive
    yield 'resume', 'resume 0 2\n'+edit(a, m, '3'), archive
    yield 'undo-past', 'resume 4\n'+archive, 'error undo 0\n'
    for i, (line, field_no, value, reason) in enumerate([
            (1, 2, '2', 'header 1'), (2, 2, '9', 'dimensions 2'),
            (2, 5, '8', 'length 2'), (2, 4, '9999', 'sum 2'),
            (3, 2, '5', 'column 3'), (4, 2, '4', 'jump 4'),
            (3, 3, '7', 'origin 0'), (3, 5, '256', 'value 3'),
            (17, 4, '123', 'mask 17')]):
        j = archive.index('#')
        lines = archive[j:].splitlines()
        fields = lines[line-1].split()
        fields[field_no] = value
        lines[line-1] = ' '.join(fields)
        yield f'corrupt-{i}', 'resume 0\n'+archive[:j]+'\n'.join(lines), f'error {reason}\n'
    yield 'truncated', 'resume 0\n'+archive[:archive.rindex('#')], 'error record 24\n'


def axes():
    a, m = subject()
    for i, (photo, plan, mask) in enumerate([
            (a, '4 h3 2 h2', m), (a, 'h1', None),
            ([[0, 0, 0], [0, 1, 1], [2, 0, 1]], 'h2 1', None),
            ([[3, 7, 9]], 'h1 2', None), ([[1], [2], [4]], 'h1', None)]):
        args = ('+\n' if mask else '\n') + pgm(photo) + (pgm(mask) if mask else '')
        yield f'twice-{i}', 'twice'+args, inspect(state(photo, mask))
        archive = edit(photo, mask, plan)
        yield f'axes-{i}', 'resize '+plan+args, archive
        n = archive.count('# cut')
        restored = replay(archive, n)
        assert restored == save(state(photo, mask), (len(photo[0]), len(photo)), [])
        yield f'restore-axes-{i}', f'resume {n}\n'+archive, restored


def neighbors(s):
    def ids(x, y):
        return s[y][x][:2]
    return {p[:2]: (ids(max(0, x-1), y), ids(min(len(row)-1, x+1), y),
                    ids(x, max(0, y-1)), ids(x, min(len(s)-1, y+1)))
            for y, row in enumerate(s) for x, p in enumerate(row)}


def audits():
    a, m = subject()
    for i, (photo, mask, plan) in enumerate([
            (a, m, '4 h3 2 h2'), (a, None, '2'),
            ([[0, 0, 0], [0, 1, 1], [2, 0, 1]], None, '1'),
            ([[0, 9, 4, 7], [1, 2, 4, 8], [4, 0, 3, 9], [8, 3, 8, 0]], None, '1')]):
        data = ('+\n' if mask else '\n') + pgm(photo) + (pgm(mask) if mask else '')
        for mode in ('full', 'local'):
            yield f'audit-{i}-{mode}', f'audit {mode} {plan}'+data, edit(photo, mask, plan, mode)


def table(s, horizontal):
    c, m = costs(field(s)), field(s, 3)
    if horizontal:
        c, m = list(zip(*c)), list(zip(*m))
    n, h = min(len(c[0]), 4), len(c)
    out = f'edges {2*n*h} {2*(n-1)*(h-1)} rows {n*h} pending 0\n'
    previous = []
    for y, (row, mask) in enumerate(zip(c, m)):
        line = []
        current = []
        for x, (v, protected) in enumerate(zip(row, mask)):
            choices = [(t+v, (x,)+p) for t, p in previous if abs(p[0]-x) <= 1]
            if protected or (y and not choices):
                line.append('-')
            elif y:
                total, path = min(choices)
                line.append(f'{total}/{path[1]}')
                current.append((total, path))
            else:
                line.append(str(v))
                current.append((v, (x,)))
        out += ' '.join(line)+'\n'
        previous = current
    return 2*n*h, out


def strip_scenes():
    a, m = subject()
    cross = [[0, 0, 0], [0, 1, 1], [2, 0, 1]]
    for name, photo, mask, plan in [
            ('cross', cross, None, '2'),
            ('return', cross, [[255, 0, 255], [0]*3, [0]*3], '2'),
            ('switch', a, m, '4 h3 2'),
            ('blocked', a, [[0]*5, [255]*5, [0]*5, [0]*5], '2'),
            ('narrow', [[2, 1]], None, '1'),
            ('ties', [[1]*7 for _ in range(4)], None, '5'),
            ('zigzag', [[3]*6 for _ in range(7)],
             [[0 if x == y else 255 for x in range(6)] for y in [1, 2, 3, 4, 5, 4, 3]], '4')]:
        data = ('+\n' if mask else '\n') + pgm(photo) + (pgm(mask) if mask else '')
        yield name, plan+data, photo, mask, plan


def strip_cases():
    for name, packet, photo, mask, plan in strip_scenes():
        yield name, 'audit strips '+packet, edit(photo, mask, plan, 'strips')


def traffic(s, horizontal, index):
    sent, text = table(s, horizontal)
    header, *rows = text.splitlines()
    lines = [row.split() for row in rows]
    answer = best(field(s), field(s, 3), horizontal)
    path = answer[1] if answer else []
    axis = 'H' if horizontal else 'V'
    report = f'attempt {index} {axis}\n{header}\n'
    w, h = len(lines[0]), len(lines)
    for i in range(1, min(w, 4)):
        x = (w//4)*i + min(w % 4, i)
        for a, b in ((x-1, x), (x, x-1)):
            reachable = sum(row[a] != '-' for row in lines[:-1])
            parents = sum(row[b].endswith(f'/{a}') for row in lines[1:])
            chosen = sum(pair == (a, b) for pair in zip(path, path[1:]))
            report += f'link {a} {b} {h-1} {reachable} {parents} {chosen}\n'
    return sent, report


def routes():
    a = '5 8 0 0 11 0 11'
    b = '5 8 1 1 99 1 99'
    c = '5 8 2 2 42 2 42'
    for name, records, answer in [
            ('reverse', [c, b, a], 'accepted 6\n0 right 1 99\n1 left 0 11\n1 right 2 42\n2 left 1 99'),
            ('duplicate', [a, b, a], 'error duplicate 0'),
            ('old', [a, b.replace('5 8', '5 7'), c], 'error row-tag 1'),
            ('cut-tag', [c.replace('5 8', '6 8')], 'error cut-tag 2'),
            ('missing', [a, b], 'error incomplete 2'),
            ('empty', ['5 8 3 3 0 3 0'], 'error empty 3'),
            ('column', [a.replace('0 11', '1 11')], 'error boundary 0'),
            ('inconsistent', [b[:-1]+'0'], 'error inconsistent 1')]:
        yield name, f'edges\n3 5 8 {len(records)}\n'+'\n'.join(records), answer+'\n'


def verification(archive):
    n = archive.count('# cut ')
    removed = archive.count('# drop ')
    protected = sum(line.endswith(' 255') for line in archive.splitlines()
                    if line.startswith('# keep '))
    return f'verified {n} removed {removed} protected {protected}\n'


def export_cases(name, archive, image, mask):
    original = field(state(image, mask), 3)
    keeps = [int(line.split()[-1]) for line in archive.splitlines() if line.startswith('# keep ')]
    w = int(archive.split()[1])
    yield name+'-mask', 'mask\n'+archive, pgm([keeps[i:i+w] for i in range(0, len(keeps), w)])
    layers = archive.split('# cut ')[1:]
    for i, layer in enumerate(layers):
        for line in layer.splitlines():
            if line.startswith('# drop '):
                x, y = map(int, line.split()[3:5])
                original[y][x] = 1 + i*253//max(1, len(layers)-1)
    yield name+'-map', 'map\n'+archive, pgm(original)


def archives():
    for name, _, a, m, plan in strip_scenes():
        archive = edit(a, m, plan)
        reply = verification(archive)
        data = ('+\n' if m else '\n') + pgm(a) + (pgm(m) if m else '')
        yield name+'-compare', 'compare'+data+archive, reply
        yield name+'-verify', 'verify\n'+archive, reply
        yield from export_cases(name, archive, a, m)
    # A tied alternative and a false cost both leave a complete, reversible log.
    a = [[1, 1]]
    fair = edit(a, None, '1')
    wrong = fair.replace('cut 2 1 0', 'cut 2 1 1')
    tie = fair.replace('drop 0 0 0', 'drop 1 1 0').replace('keep 1 0', 'keep 0 0')
    for name, bad in [('cost', wrong), ('route', tie)]:
        yield name+'-structural', 'resume 1\n'+bad, save(state(a), (2, 1), [])
        yield name+'-decision', 'verify\n'+bad, f'error {name} 0\n'
    yield 'source-size', 'compare\n'+pgm([[1]])+fair, 'error source-size 0\n'
    yield 'source-sample', 'compare\n'+pgm([[1, 2]])+fair, 'error source-sample 1\n'
    yield 'source-mask', 'compare+\n'+pgm(a)+pgm([[255, 0]])+fair, 'error source-mask 0\n'
    yield 'bad-method', 'audit other 1\n'+pgm(a), 'error command 0\n'
    yield 'bad-sign', 'resize +1\n'+pgm(a), 'error target 0\n'
    # Exercise the supplied files with the same expected scene as the model.
    photo, mask = subject()
    pictures = ''.join((HERE / 'fixtures' / f'{name}.pgm').read_text()
                       for name in ('subject', 'mask'))
    yield 'subject-files', 'resize 2+\n'+pictures, edit(photo, mask, '2')
    yield 'cross-file', 'cost\n'+(HERE / 'fixtures/cross.pgm').read_text(), '0 1 1\n3 1 1\n4 2 1\n'
