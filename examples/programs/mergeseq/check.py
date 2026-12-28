"""Run one cumulative batch, with independent Python and Rust witnesses."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile
import time

from model import predict

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def compare(name, expected, actual):
    if expected != actual:
        diff = difflib.unified_diff(expected.splitlines(), actual.splitlines(),
                                    'expected', name, n=1, lineterm='')
        raise SystemExit('\n'.join(list(diff)[:22]))


def run(cmd, log):
    return subprocess.run(cmd, input=log, text=True, stdout=subprocess.PIPE,
                          timeout=int(os.environ.get('MERGESEQ_TIMEOUT', '1800')), check=True).stdout


def verify(name, expected, actual, timed):
    if timed:
        lines = actual.splitlines(keepends=True)
        timing = [line for line in lines if line.startswith('ns total ')]
        if len(timing) != 1 or int(timing[0].split()[2]) <= 0:
            raise AssertionError(f'{name} missing timing')
        print(name, timing[0].strip(), flush=True)
        lines.remove(timing[0])
        actual = ''.join(lines)
    compare(name, expected, actual)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['native', 'interpreter'])
    parser.add_argument('--through', required=True, type=int, choices=range(1, 14))
    args = parser.parse_args()
    log = expected = ''
    speed_log = speed_expected = ''
    for n in range(1, args.through + 1):
        if n == 11:
            log += (HERE / 'delta.log').read_text()
            expected += (HERE / 'delta.out').read_text()
            speed_log = (HERE / '11.log').read_text()
            speed_expected = (HERE / '11.out').read_text()
            continue
        log += (HERE / f'{n:02}.log').read_text()
        expected += (HERE / f'{n:02}.out').read_text()
    compare('python', expected + speed_expected,
            ''.join(s + '\n' for s in predict(log + speed_log)))
    (ROOT / 'target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
        rust = Path(tmp) / 'oracle'
        subprocess.run(['rustc', '-O', '--edition=2021', HERE / 'oracle.rs', '-o', rust],
                       timeout=30, check=True)
        verify('rust', expected + speed_expected, run([rust], log + speed_log), bool(speed_log))
        cmd = [os.environ['VALVALIA_COMPILER'], 'run', HERE / 'main.vva',
               '--engine', args.engine, '--grant', 'input', '--grant', 'out']
        start = time.monotonic()
        compare(args.engine, expected, run(cmd, log))
        if args.through >= 12:
            import ownership
            ownership.check(cmd[0], args.engine, tmp)
        if args.through >= 13:
            import parallel
            parallel.check(cmd[0], args.engine, tmp)
        if speed_log:
            bench = cmd.copy()
            bench[2] = HERE / 'benchmark.vva'
            bench.extend(['--grant', 'timer'])
            verify(args.engine, speed_expected, run(bench, speed_log), True)
            expected += speed_expected
        print(f'{args.engine} through {args.through} PASS {expected.count(chr(10))} rows '
              f'{time.monotonic() - start:.3f}s')


if __name__ == '__main__':
    main()
