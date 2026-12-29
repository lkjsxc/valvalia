"""Run from the repository root with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time

import joined
import mutation
import oracle
import ownership
import speed

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ['VALVALIA_COMPILER']).resolve()
FLAGS = ['--no-store', '--library-dir', COMPILER.parent / 'library']


def run(argv, data=b''):
    return subprocess.run(argv, input=data, capture_output=False, stdout=subprocess.PIPE,
                          check=True, timeout=300).stdout


def compare(who, names, expected, actual):
    if expected == actual:
        return
    i = next((i for i, (x, y) in enumerate(zip(expected, actual)) if x != y),
             min(len(expected), len(actual)))
    case = min(expected[:i].count(b'\0'), len(names) - 1)
    raise ValueError(f'{who} {names[case]} at byte {i}, expected {expected[i:i+90]!r}, '
                     f'got {actual[i:i+90]!r}')


def successive(command, who, work):
    a, mask = oracle.subject()
    first = ('resize 4+\n'+oracle.pgm(a)+oracle.pgm(mask)).encode()
    final = work / 'single.expected'
    final.write_bytes(oracle.edit(a, mask, '2').encode())
    archive = run(command, first)
    for goal in (3, 2):
        archive = run(command, f'resume 0 {goal}\n'.encode()+archive)
    compare(who, ['successive cuts'], final.read_bytes(), archive)
    print(f'{who} three separate invocations matched the single resize')


def check(engine, stage, work):
    rust = work / 'reference'
    run(['rustc', '-O', '--edition=2021', HERE / 'model.rs', '-o', rust])
    names, inputs, answers = zip(*oracle.cases(stage))
    data = '\0'.join(inputs).encode()
    expected = work / 'expected'
    expected.write_bytes('\0'.join(answers).encode())
    compare('Rust', names, expected.read_bytes(), run([rust], data))
    command = [COMPILER, 'run', HERE / 'main.vva', *FLAGS, '--engine', engine,
               '--grant', 'input', '--grant', 'out']
    ir = work / 'seam.vvair'
    run([COMPILER, 'ir', command[2], *FLAGS, '-o', ir])
    command[2] = ir
    start = time.monotonic()
    result = run(command, data)
    compare(engine, names, expected.read_bytes(), result)
    if stage >= 10:
        mutation.verify(command, work, run, compare, result.split(b"\0")[names.index("cross")])
    if stage >= 13:
        successive([rust], 'Rust', work)
        successive(command, engine, work)
        joined.check(engine, COMPILER, FLAGS, ir, rust, work, run, compare)
    if stage >= 12:
        ownership.check(COMPILER, FLAGS, engine, work)
    if stage >= 11:
        program = command
        if engine == 'native':
            binary = work / 'seam'
            run([COMPILER, 'build', ir, *FLAGS, '--grant', 'input', '--grant', 'out', '-o', binary])
            program = [binary]
        speed.measure(engine, program, rust, work, run, compare)
    print(f'{engine} through {stage} complete {len(names)}/{len(names)} cases, '
          f'{expected.stat().st_size} bytes, {time.monotonic()-start:.3f}s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=('interpreter', 'native'))
    parser.add_argument('--through', type=int, choices=range(1, 14), default=13)
    args = parser.parse_args()
    Path('target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir='target') as folder:
        check(args.engine, args.through, Path(folder))
