"""Run from the repository root. Compare the complete output, including errors."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import time

import fixtures

HERE = Path(__file__).resolve().parent
COMPILER = os.environ['VALVALIA_COMPILER']


def run(command, data=b'', timeout=1200):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True,
                          timeout=timeout).stdout


def compare(name, want, got):
    if want != got:
        i = next((i for i, pair in enumerate(zip(want, got)) if pair[0] != pair[1]),
                 min(len(want), len(got)))
        raise ValueError(f'{name} byte {i}, expected {want[i:i+50]!r}, got {got[i:i+50]!r}')


def check(options, work):
    model = work / 'model'
    run(['rustc', '-Awarnings', '--edition=2021', HERE / 'model.rs', '-o', model])
    cases = list(fixtures.cases(options.through))
    script = b''.join(data for _, data in cases)
    expected = work / 'expected'
    expected.write_bytes(run([model], script))
    command = [COMPILER, 'run', HERE / 'main.vva', '--engine', options.engine,
               '--grant', 'input', '--grant', 'out']
    start = time.monotonic()
    actual = run(command, script)
    elapsed = time.monotonic() - start
    compare('replies', expected.read_bytes(), actual)
    if options.through >= 9:
        recovery(command, model, work)
    if options.mutation:
        mutation(command, model, work)
    print(f'{options.engine} through {options.through}, {len(cases)} cases, '
          f'{len(list(fixtures.splits()))} splits, {len(actual)} bytes, {elapsed:.3f}s complete')


def disk_command(command, root):
    root.mkdir()
    disk = command.copy()
    disk[2] = HERE / 'durable.vva'
    return disk + ['--grant', f'files={root.resolve()}']


def after(model, setup, reads):
    initial = run([model], setup)
    both = run([model], setup + reads)
    compare('oracle setup', initial, both[:len(initial)])
    return both[len(initial):]


def recovery(command, model, work):
    base, batch, reads, prefix, tail = fixtures.recovery_rows()
    before = fixtures.commands(*base)
    full = before + fixtures.commands(*batch)
    probes = fixtures.commands(*reads)
    expected = run([model], full)
    journal = prefix + tail
    memory = fixtures.packet(10) + full + fixtures.packet(11)
    compare('memory log', expected + journal, run(command, memory))

    root = work / 'recovery'
    disk = disk_command(command, root)
    compare('initial file replies', expected, run(disk, full))
    original = root / '0.aof'
    compare('append log', journal, original.read_bytes())
    old = after(model, before, probes)
    new = after(model, full, probes)
    if old == new:
        raise ValueError('tail has no observable effect')

    # File zero loads at process startup. Open a new independent file and
    # construct a fresh server for each subsequent byte cut.
    script = bytearray(probes)
    replies = bytearray(new)
    paths = [(original, journal)]
    for cut in range(len(tail) + 1):
        slot = cut + 1
        path = root / f'{slot}.aof'
        path.write_bytes(prefix + tail[:cut])
        script.extend(fixtures.packet(10, str(slot).encode()) + probes)
        complete = cut == len(tail)
        replies.extend(new if complete else old)
        paths.append((path, journal if complete else prefix))
    want = work / 'recovery.expected'
    want.write_bytes(replies)
    compare('tail recovery', want.read_bytes(), run(disk, script))
    suffix = b''.join(fixtures.record(row) for row in reads)
    for path, recovered in paths:
        compare(path.name, recovered + suffix, path.read_bytes())

    bad = root / '999.aof'
    damaged = prefix + fixtures.record(('BAD', 'k'))
    bad.write_bytes(damaged)
    compare('corrupt record', b'-CORRUPT %d\r\n' % (len(prefix) + 8),
            run(disk, fixtures.packet(10, b'999') + probes))
    compare('preserved on refusal', damaged, bad.read_bytes())
    print(f'log {len(journal)} bytes, {len(tail)+1} cuts, {len(paths)} repaired or '
          'intact files checked after append, corruption refused')


def mutation(command, model, work):
    data = fixtures.ties()
    want = run([model], data)
    before = b':1\r\n:1\r\n'
    compare('oracle', before + fixtures.frame('a', 'b'), want)
    compare('original', want, run(command, data))
    copy = work / 'mutant'
    copy.mkdir()
    for source in HERE.glob('*.vva'):
        shutil.copyfile(source, copy / source.name)
    order = copy / 'ordered.vva'
    source = order.read_text()
    assert source.count('a.name < b.name') == 1
    order.write_text(source.replace('a.name < b.name', 'left < right'))
    changed = command.copy()
    changed[2] = copy / 'main.vva'
    got = run(changed, data)
    compare('mutant must reverse just the tied pair', before + fixtures.frame('b', 'a'), got)
    print(f'tie original={want!r} insertion order mutant={got!r} rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 10), required=True)
    parser.add_argument('--mutation', action='store_true')
    args = parser.parse_args()
    Path('target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir='target') as directory:
        check(args, Path(directory))
