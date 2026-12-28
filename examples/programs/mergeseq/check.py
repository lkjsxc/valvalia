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
                          timeout=50, check=True).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['native', 'interpreter'])
    parser.add_argument('--through', required=True, type=int, choices=range(1, 10))
    args = parser.parse_args()
    log = expected = ''
    for n in range(1, args.through + 1):
        log += (HERE / f'{n:02}.log').read_text()
        expected += (HERE / f'{n:02}.out').read_text()
    compare('python', expected, ''.join(s + '\n' for s in predict(log)))
    (ROOT / 'target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
        rust = Path(tmp) / 'oracle'
        subprocess.run(['rustc', '--edition=2021', HERE / 'oracle.rs', '-o', rust],
                       timeout=30, check=True)
        compare('rust', expected, run([rust], log))
        cmd = [os.environ['VALVALIA_COMPILER'], 'run', HERE / 'main.vva',
               '--engine', args.engine, '--grant', 'input', '--grant', 'out']
        start = time.monotonic()
        compare(args.engine, expected, run(cmd, log))
        print(f'{args.engine} through {args.through} PASS {expected.count(chr(10))} rows '
              f'{time.monotonic() - start:.3f}s')


if __name__ == '__main__':
    main()
