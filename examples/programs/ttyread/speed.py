"""Timed bodies and independent cut-by-cut expected output for four input families."""
from pathlib import Path
import argparse
import platform
import tempfile

NAMES = ('edit', 'single', 'sparse', 'idle')


def scenarios(n):
    assert n >= 6 and n % 6 == 0 and n <= 510
    for name in NAMES:
        profile = {
            'edit': 'line edit keep',
            'single': 'byte single keep 0 0',
            'sparse': 'byte sparse keep 3 3',
            'idle': f'byte idle keep 0 {n - 1}',
        }[name]
        words = [f'trace {profile} start {name}']
        points = []
        sizes = []
        deadlines = []
        for i in range(n):
            number = i + 1
            tick = i
            queued = editing = request = deadline = 0
            completion = ''
            reply = []
            if name == 'edit':
                request = 1
                if i == 0:
                    cmd = 'read 512'
                elif i == n - 1:
                    cmd = 'byte 10'
                    request = 0
                    completion = f' read 1 0 {i} line'
                    reply = [(120, j) for j in range(2, n)] + [(10, n)]
                else:
                    cmd = 'byte 120'
                    editing = i
            elif name == 'single':
                cmd = 'byte 65' if i % 2 == 0 else 'read 1'
                if i % 2 == 0:
                    queued = 1
                else:
                    completion = f' read {number} {i} {i} immediate'
                    reply = [(65, i)]
            elif name == 'sparse':
                block, phase = divmod(i, 6)
                start = 10 * block
                tick = start + [0, 1, 3, 5, 7, 9][phase]
                cmd = ['read 3', 'advance', 'byte 65', 'byte 66', 'advance', 'advance'][phase]
                request = 6 * block + 1
                queued = [0, 0, 1, 2, 2, 0][phase]
                if queued:
                    deadline = start + (6 if phase == 2 else 8)
                if phase == 5:
                    completion = f' read {request} {start} {start + 8} expiry'
                    reply = [(65, request + 2), (66, request + 3)]
                    request = 0
            else:
                cmd = 'read 3' if i == 0 else 'advance'
                if i == n - 1:
                    completion = f' read 1 0 {i} expiry'
                else:
                    deadline = n - 1
                    request = 1
            completion += ''.join(f' {b}@{j}' for b, j in reply)
            words.append(f'{tick} {cmd}')
            points.append(f'{number} {queued} {editing} 0 {request} {deadline}{completion}')
            sizes.append((queued + editing, len(reply)))
            deadlines.append(deadline)
        yield name, ' '.join(words), points, sizes, deadlines


def validate(data, scenarios):
    times = {}
    lines = iter(data.decode().splitlines())
    for name, _, points, sizes, deadlines in scenarios:
        n = len(points)
        changed = [a != b for a, b in zip([0] + deadlines, deadlines)]
        for variant in ('replay', 'carry'):
            fields = next(lines).split()
            assert len(fields) == 6 and fields[0] == variant, fields
            weights = list(range(n, 0, -1)) if variant == 'replay' else [1] * n
            cost = [sum(weights), sum(q for q, _ in sizes),
                    sum(w * c for w, c in zip(weights, changed)),
                    sum(w * b for w, (_, b) in zip(weights, sizes))]
            assert list(map(int, fields[1:5])) == cost, (name, variant, cost, fields)
            for point in points:
                got = next(lines)
                assert got == point, (name, variant, point, got)
            times[name, variant] = (cost, int(fields[-1]))
        assert next(lines) == '.'
    assert next(lines, None) is None
    return times


def sample(engine, tmp, n, invoke, compiler, flags, here):
    cases = list(scenarios(n))
    if engine == 'rust':
        binary = tmp / 'measure'
        invoke(['rustc', '--edition=2021', '-O', here / 'measure.rs', '-o', binary])
        cmd = [binary]
    else:
        cmd = [compiler, 'run', here / 'measure.vva', *flags, '--engine', engine,
               '--grant', 'args', '--grant', 'clock', '--grant', 'out', '--']
    return validate(invoke([*cmd, *(s for _, s, *_ in cases)], timeout=600), cases)


def main():
    from check import call, V, FLAGS, HERE, TARGET
    parser = argparse.ArgumentParser()
    parser.add_argument('--size', default=96, type=int)
    args = parser.parse_args()
    measurements = {}
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        for engine in ('interpreter', 'native', 'rust'):
            measurements[engine] = sample(engine, Path(tmp), args.size, call, V, FLAGS, HERE)
    print(platform.node(), platform.machine(), args.size, 'commands per case, ns')
    print('case variant inspected retained timer_changes reply_bytes interpreter native rust ratio')
    for key, (counts, _) in measurements['rust'].items():
        i, v, r = [times[key][1] for times in measurements.values()]
        print(*key, *counts, i, v, r, f'{i / v:.2f}')
    print('complete 24/24 timed series checked at every cut')


if __name__ == '__main__':
    main()
