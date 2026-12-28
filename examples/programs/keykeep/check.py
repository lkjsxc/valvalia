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
    if options.mutation:
        mutation(command, model, work)
    print(f'{options.engine} through {options.through}, {len(cases)} cases, '
          f'{len(list(fixtures.splits()))} splits, {len(actual)} bytes, {elapsed:.3f}s complete')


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
    parser.add_argument('--through', type=int, choices=range(1, 8), required=True)
    parser.add_argument('--mutation', action='store_true')
    args = parser.parse_args()
    Path('target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir='target') as directory:
        check(args, Path(directory))
