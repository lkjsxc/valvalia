"""Run a cumulative, byte-for-byte differential check from the repo root."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from fixtures import cases, leb

HERE = Path(__file__).resolve().parent
OUT = Path('target/modulestep')
RUST = shutil.which('rustc') or str(Path.home() / '.cargo/bin/rustc')


def run(command, data=b''):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=50).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, required=True, choices=range(1, 10))
    args = parser.parse_args()
    compiler = os.environ['VALVALIA_COMPILER']
    OUT.mkdir(parents=True, exist_ok=True)
    rows = list(cases(args.through))
    data = b''.join(bytes([tag]) + leb(len(b)) + b for _, tag, b, _ in rows)
    (OUT / 'input.bin').write_bytes(data)
    run([RUST, '--edition=2021', HERE / 'model.rs', '-o', OUT / 'model'])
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
    print(f'PASS {args.engine} through {args.through}, {len(rows)} cases')


if __name__ == '__main__':
    main()
