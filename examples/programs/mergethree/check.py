"""Batch comparisons against independent Rust and Python witnesses."""
import argparse
import ast
from itertools import product
import os
from pathlib import Path
import subprocess
import tempfile
import random
import shutil
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / 'target'
COMPILER = os.environ['VALVALIA_COMPILER']


def call(command, data=b''):
    result = subprocess.run(command, input=data, cwd=ROOT, stdout=subprocess.PIPE,
                            timeout=150)
    result.check_returncode()
    return result.stdout


def packet(op, *fields):
    return ' '.join([op] + [x.hex() or '-' for x in fields])


def small():
    return [b''.join(rows) for n in range(5) for rows in product((b'a\n', b'b\n'), repeat=n)]


def distance(a, b):
    # Longest common subsequence, keeping one row.
    row = [0] * (len(b) + 1)
    for line in a:
        old = row
        row = [0]
        for j, other in enumerate(b):
            row.append(old[j] + 1 if line == other else max(old[j+1], row[-1]))
    return len(a) + len(b) - 2 * row[-1]


def cases(stage):
    yield from (HERE / 'fixtures/lines.txt').read_text().splitlines()
    if stage >= 2:
        for a, b in product(small(), repeat=2):
            yield packet('D', a, b)
    if stage >= 3:
        yield from (HERE / 'fixtures/ties.txt').read_text().splitlines()
        for a, b in product(small(), repeat=2):
            yield packet('S', a, b)
    if stage >= 4:
        yield from (HERE / "fixtures/hunks.txt").read_text().splitlines()
    if stage >= 5:
        for seed in range(20):
            rng = random.Random(seed)
            base = [bytes((97+i, 10)) for i in range(seed % 8)]
            side = base.copy()
            for _ in range(1 + seed % 4):
                i = rng.randrange(len(side)+1)
                side[i:i+rng.randrange(3)] = [b'x\n'] * rng.randrange(3)
            a, b = b''.join(base), b''.join(side)
            yield packet('M', a, a, b)
            yield packet('M', a, b, a)
    if stage >= 6:
        for left, right in [('xbc', 'ayc'), ('axc', 'aybc'), ('axc', 'abyc'),
                            ('bc', 'yabc'), ('ab', 'abcy'), ('xbc', 'abyc'),
                            ('xac', 'abcy'), ('xa', 'aybc')]:
            yield triple('M', 'abc', left, right)
            yield triple('M', 'abc', right, left)
    if stage >= 7:
        for base, left, right in [
                ('abcdefghi', 'aXeYi', 'abcZhi'),
                ('abcdefghi', 'XdeYi', 'abZghW'),
                ('abcdefg', 'aXefg', 'abYdefg'),
                ('abc', 'aXc', 'aYc'),
                ('abc', '', 'abXc')]:
            yield triple('M', base, left, right)
            yield triple('M', base, right, left)
    if stage >= 8:
        yield from (HERE / 'fixtures/gap.txt').read_text().splitlines()
        for base, left, right in [
                ('abc', 'axc', 'axc'), ('ab', 'axb', 'axb'), ('a', '', ''),
                ('', 'x', 'y'), ('abc', 'abcx', 'abcy'), ('ab', 'xab', 'xab')]:
            yield triple('M', base, left, right)
    if stage >= 9:
        for args in resolution_cases():
            for op in 'blrm':
                yield packet(op, *args)


def resolution_cases():
    yield b'', b'', b''
    yield b'a\nb', b'a\nx', b'a\ny'
    yield b'a', b'', b'b\n'
    yield b'', b'left', b'right'
    yield b'a\nb\n', b'a\nx\nb\n', b'a\ny\nb\n'
    yield b'\x00\t\xff"\\', b'line\r\n', b'\r'
    yield b'a\nb\nc', b'x\nb\nu', b'y\nb\nv'
    yield b'a\n', b'x\r\n', b'a\n'
    yield b'a', b'a', b'a'
    yield b'a\n', bytes(range(256)), bytes(range(256))


def triple(op, *texts):
    return packet(op, *(b''.join(c.encode() + b'\n' for c in text) for text in texts))


def replay(a, b, steps):
    i = j = 0
    forward, backward = bytearray(), bytearray()
    for step in steps:
        if step == '=':
            assert a[i] == b[j]
            forward.extend(a[i])
            backward.extend(b[j])
        elif step == '-':
            backward.extend(a[i])
        else:
            assert step == '+'
            forward.extend(b[j])
        i += step != '+'
        j += step != '-'
    assert (i, j) == (len(a), len(b))
    assert forward == b''.join(b) and backward == b''.join(a)


def verify(case, answer):
    op, *raw = case.split()
    fields = [bytes.fromhex(x) if x != '-' else b'' for x in raw]
    if op == 'S':
        _, cost, path = answer.split()
        steps = '' if path == '.' else path
        a, b = (x.splitlines(True) for x in fields)
        assert steps.count('+') + steps.count('-') == int(cost) == distance(a, b)
        replay(a, b, steps)
    if op == 'D':
        assert int(answer[2:]) == distance(*(x.splitlines(True) for x in fields))
    if op == 'L':
        recovered = b''.join(bytes.fromhex(x.split('=')[1]) for x in answer.split()[2:])
        assert recovered == fields[0]


def audit_cases(requests, answers):
    for case, answer in zip(requests, answers, strict=True):
        if case[0] in 'blrm':
            header, regions, pieces = answer.rsplit(' |', 2)
            data = ast.literal_eval('b' + header.split(' ', 3)[3])
            yield ('V' + case[1:] + ' ' + answer,
                   f'V {len(regions.split())} {len(pieces.split())} {len(data)}')
    prefix = 'V 61 61 61 '
    correct = 'm 0 open "a" | K:0-1:0-1:0-1 | 0:B:0-1'
    for old, new, expected in [
            ('K:0-1', 'K:0-2', 'base 0'),
            ('K:0-1:0-1', 'K:0-1:0-3', 'left 0'),
            ('0-1 |', '0-0 |', 'right 0'),
            ('K:', 'A:', 'kind 0'),
            ('0:B:', '1:B:', 'origin 0'),
            ('0:B:', '0:R:', 'source 0'),
            ('B:0-1', 'B:1-1', 'offset 0'),
            ('B:0-1', 'B:0-2', 'length 0'),
            ('"a"', '"b"', 'byte 0'),
            ('open', 'lf', 'ending'),
            ('m 0', 'm 1', 'conflicts'),
            ('m 0', 'z 0', 'policy'),
            (' 0:B:0-1', '', 'piece 0'),
            (' K:0-1:0-1:0-1', '', 'region 0'),
            ('K:0-1', 'K:2-1', 'reversed 17'),
            ('K:0-1', 'K:10000000-1', 'number 17'),
            ('"a"', r'"\q"', 'escape 11'),
    ]:
        assert old in correct
        yield prefix + correct.replace(old, new, 1), 'error ' + expected


def compare(engine, oracle, requests, source=HERE, audit=False):
    data = ('\n'.join(requests) + '\n').encode()
    expected = call([oracle], data).decode().splitlines()
    assert len(expected) == len(requests) > 0
    if audit:
        extra = list(audit_cases(requests, expected))
        requests.extend(case for case, _ in extra)
        expected.extend(want for _, want in extra)
        data = ('\n'.join(requests) + '\n').encode()
    command = [COMPILER, 'run', source / 'main.vva', '--engine', engine,
               '--grant', 'input', '--grant', 'out']
    start = time.monotonic()
    observed = call(command, data).decode().splitlines()
    elapsed = time.monotonic() - start
    for case, want, got in zip(requests, expected, observed, strict=True):
        if want != got:
            raise AssertionError(f'{case[:200]}\nwant {want[:500]}\n got {got[:500]}')
        if not case.startswith('V '):
            verify(case, got)
    return elapsed


def mutation(engine, oracle, work):
    # Same case, oracle and comparison path. Refuse an unrelated failure.
    case = (HERE / 'fixtures/gap.txt').read_text().strip()
    compare(engine, oracle, [case])
    scratch = Path(work) / 'mutant'
    shutil.copytree(HERE, scratch)
    file = scratch / 'sweep.vva'
    text = file.read_text()
    test = 'return a.lo == b.lo;'
    assert text.count(test) == 1
    file.write_text(text.replace(test, 'return false;'))
    try:
        compare(engine, oracle, [case], scratch)
    except AssertionError as failure:
        expected = 'M 1 610a620a K:0-1:0-1:0-1 C:1-1:1-2:1-2=780a//790a K:1-2:2-3:2-3'
        wrong = ('M 0 610a780a790a620a K:0-1:0-1:0-1 L:1-1:1-2:1-1 '
                 'R:1-1:2-2:1-2 K:1-2:2-3:2-3')
        assert str(failure) == f'{case}\nwant {expected}\n got {wrong}', failure
        print(f'{engine} original passed and mutant rejected exactly\n{failure}')
        return
    raise AssertionError('same-gap mutant survived')


def speeds():
    base = [f'{n}\n'.encode() for n in range(500)]
    left, right = base.copy(), base.copy()
    left[120], right[330] = b'X\n', b'Y\n'
    yield 'equal500', packet('m', *(b''.join(x) for x in (base, left, right)))
    sample = [b'%d\\n' % n for n in range(10)]
    yield 'equal10', packet('m', b''.join(sample), b'X\\n' + b''.join(sample[1:]),
                            b''.join(sample[:-1]) + b'Y\\n')
    yield 'ties100', triple('m', 'ab'*50, 'ba'*50, 'ba'*49+'bb')
    for count in (60, 5):
        yield f'conflicts{count}', triple('m', 'ak'*count, 'xk'*count, 'yk'*count)


def benchmark(engine, oracle, work):
    ir = Path(work) / 'main.vvair'
    call([COMPILER, 'ir', HERE / 'main.vva', '-o', ir])
    for name, case in speeds():
        data = (case + '\n').encode()
        expected = call([oracle], data)
        if name.startswith('conflicts'):
            assert expected.split()[1] == name[9:].encode()
        start = time.monotonic()
        observed = call([COMPILER, 'run', ir, '--engine', engine,
                         '--grant', 'input', '--grant', 'out'], data)
        elapsed = time.monotonic() - start
        assert observed == expected, name
        print(f'{engine} {name} {elapsed:.4f}s {len(observed)} bytes', flush=True)


def ownership(engine, work):
    tests = {
        'aliases': ('6:13: E_BORROW cursor conflicts', 'E0499'),
        'conflict': ('4:1: E_BORROW local conflicts', 'E0515'),
        'growth': ('5:5: E_BORROW input conflicts', 'E0502'),
        'marker': ('5:5: E_BORROW temporary conflicts', 'E0597'),
        'moved': ('6:18: E_MOVE part.data', 'E0382'),
    }
    for stem, (diagnostic, rust_code) in tests.items():
        for suffix in ('', '_ok'):
            filename = HERE / 'fixtures/ownership' / (stem + suffix + '.vva')
            rust = ['rustc', '--edition=2021', '-Awarnings', '--emit=metadata',
                    '-o', Path(work) / 'control.rmeta', filename]
            vva = [COMPILER, 'run', filename, '--engine', engine]
            for cmd, reason in ((rust, f'error[{rust_code}]'),
                                (vva, f'{filename.name}:{diagnostic}')):
                trial = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=25)
                if suffix:
                    assert trial.returncode == 0, trial.stderr
                else:
                    assert trial.returncode > 0 and reason.encode() in trial.stderr, trial
        print(f'{engine} {stem} refused {diagnostic} / {rust_code}, twin accepted')
    print('ownership complete 10/10')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 13), required=True)
    parser.add_argument('--mutation', action='store_true')
    parser.add_argument('--part', choices=['speed', 'pairs', 'regions', 'ownership'])
    args = parser.parse_args()
    TARGET.mkdir(exist_ok=True)
    requests = list(cases(args.through))
    with tempfile.TemporaryDirectory(dir=TARGET) as work:
        oracle = Path(work) / 'oracle'
        call(['rustc', '--edition=2021', HERE / 'oracle.rs', '-o', oracle])
        if args.mutation:
            mutation(args.engine, oracle, work)
            return
        if args.through >= 12 and args.part in (None, 'ownership'):
            ownership(args.engine, work)
            if args.part:
                return
        if args.through >= 11 and args.part in (None, 'speed'):
            benchmark(args.engine, oracle, work)
            if args.part == 'speed':
                print('speed complete 5/5')
                return
        if args.part == 'pairs':
            requests = [x for x in requests if x[0] in 'DS']
        if args.part == 'regions':
            requests = [x for x in requests if x[0] not in 'DS']
        audit = args.through >= 10 and args.part != 'pairs'
        elapsed = compare(args.engine, oracle, requests, audit=audit)
        print(f'{args.engine} through {args.through} complete {len(requests)}/{len(requests)} {elapsed:.3f}s')


if __name__ == '__main__':
    main()
