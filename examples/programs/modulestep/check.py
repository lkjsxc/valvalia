"""Run a cumulative, byte-for-byte differential check from the repo root."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from fixtures import benchmarks, blob, cases, leb
from statistics import median

HERE = Path(__file__).resolve().parent
OUT = Path('target/modulestep')
RUST = shutil.which('rustc') or str(Path.home() / '.cargo/bin/rustc')


def run(command, data=b''):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=50).stdout


def measure(compiler, engine):
    tests = benchmarks()
    batch = b''.join(blob(data) for _, data, _ in tests) * 3
    model = run([OUT / 'model', '--bench'], batch)
    actual = run([compiler, 'run', HERE / 'bench.vva', '--engine', engine,
                  '--grant', 'input', '--grant', 'out', '--grant', 'clock'], batch)
    times = {}
    for label, output in [('rust', model), (engine, actual)]:
        lines = output.splitlines()
        assert len(lines) == 3 * len(tests)
        times[label] = []
        for i, (name, _, answer) in enumerate(tests):
            samples = []
            for line in lines[i::len(tests)]:
                ns, result = line.split(b' ', 1)
                assert result.split()[1] == str(answer).encode(), (name, result)
                samples.append(int(ns))
            times[label].append(median(samples))
    assert [v.split(b' ', 1)[1] for v in model.splitlines()] == [
        v.split(b' ', 1)[1] for v in actual.splitlines()]
    for (name, _, _), rust, elapsed in zip(tests, times['rust'], times[engine]):
        print(f'{name} {engine} {elapsed} ns Rust {rust} ns ratio {elapsed/rust:.2f}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    compiler = os.environ['VALVALIA_COMPILER']
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(cases(args.through))
    data = b''.join(bytes([tag]) + leb(len(b)) + b for _, tag, b, _ in rows)
    (OUT / 'input.bin').write_bytes(data)
    run([RUST, '-O', '--edition=2021', HERE / 'model.rs', '-o', OUT / 'model'])
    expected = run([OUT / 'model'], data)
    (OUT / 'expected.txt').write_bytes(expected)
    assert len(expected.splitlines()) == len(rows)
    for (name, _, _, answer), line in zip(rows, expected.splitlines()):
        if answer == "reject" and line.startswith(b"! "):
            continue
        if answer is not None and answer.encode() != line:
            raise SystemExit(f'{name} Python {answer!r}, Rust {line!r}')
    actual = run([compiler, 'run', HERE / 'main.vva', '--engine', args.engine,
                  '--grant', 'input', '--grant', 'out'], data)
    (OUT / (args.engine + '.txt')).write_bytes(actual)
    if actual != expected:
        for row, want, got in zip(rows, expected.splitlines(), actual.splitlines()):
            if want != got:
                raise SystemExit(f'{row[0]} expected {want!r}, got {got!r}')
        raise SystemExit(f'output length {len(actual)}, expected {len(expected)}')
    if args.through >= 11:
        measure(compiler, args.engine)
    if args.through >= 12:
        from ownership import verify
        verify(compiler, RUST, OUT)
    if args.through >= 13:
        from paired import verify
        verify(run, compiler, args.engine, HERE, OUT)
    print(f'PASS {args.engine} through {args.through}, {len(rows)} cases')


if __name__ == '__main__':
    main()
