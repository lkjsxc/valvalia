"""Batch comparisons against independent Rust and Python witnesses."""
import argparse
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
                            timeout=50)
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


def compare(engine, oracle, requests, source=HERE):
    data = ('\n'.join(requests) + '\n').encode()
    expected = call([oracle], data).decode().splitlines()
    assert len(expected) == len(requests) > 0
    command = [COMPILER, 'run', source / 'main.vva', '--engine', engine,
               '--grant', 'input', '--grant', 'out']
    start = time.monotonic()
    observed = call(command, data).decode().splitlines()
    elapsed = time.monotonic() - start
    for case, want, got in zip(requests, expected, observed, strict=True):
        if want != got:
            raise AssertionError(f'{case[:200]}\nwant {want[:500]}\n got {got[:500]}')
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 10), required=True)
    parser.add_argument('--mutation', action='store_true')
    args = parser.parse_args()
    TARGET.mkdir(exist_ok=True)
    requests = list(cases(args.through))
    with tempfile.TemporaryDirectory(dir=TARGET) as work:
        oracle = Path(work) / 'oracle'
        call(['rustc', '--edition=2021', HERE / 'oracle.rs', '-o', oracle])
        if args.mutation:
            mutation(args.engine, oracle, work)
            return
        elapsed = compare(args.engine, oracle, requests)
        print(f'{args.engine} through {args.through} complete {len(requests)}/{len(requests)} {elapsed:.3f}s')


if __name__ == '__main__':
    main()
