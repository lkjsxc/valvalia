"""Run a cumulative corpus as one bounded stdin exchange per engine."""
import argparse
import os
from pathlib import Path
import subprocess

from oracle import expected, logs, limits

HERE = Path(__file__).resolve().parent
WORK = Path('target/reeltrace')


def command(engine, width=None):
    if engine == 'rust':
        return [str(WORK / 'witness')]
    compiler = Path(os.environ['VALVALIA_COMPILER'])
    return [str(compiler), 'run', str(HERE / 'main.vva'), '--no-store',
            '--library-dir', str(compiler.parent / 'library'), '--engine', engine,
            '--grant', 'input', '--grant', 'out'] + (
               ['--grant', f'threads={width}'] if width is not None else [])


def check(engine, stage, pressure=False, width=1):
    cases = list(limits() if pressure else logs(stage))
    answers = [expected(log) for log in cases]
    payload = ''.join(log + '.\n' for log in cases)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / 'requests.txt').write_text(payload)
    (WORK / 'answers.txt').write_text(''.join(answers))
    passed = 0
    reason = 'failed'
    try:
        if not answers or len(payload) > 1000000 or sum(map(len, answers)) > 4000000:
            raise ValueError('empty or oversize test corpus')
        data = subprocess.run(command(engine, width if stage >= 13 else None), input=payload.encode(),
                              stdout=subprocess.PIPE, timeout=180, check=True).stdout
        (WORK / f'{engine}.out').write_bytes(data)
        actual = data.decode().split('.\n')
        for i, answer in enumerate(answers):
            got = actual[i] + '.\n' if i < len(actual) - 1 else ''
            if answer != got:
                print(f'case {i+1}\n{cases[i][:600]}')
                for a, b in zip(answer.splitlines(), got.splitlines()):
                    if a != b:
                        print(f'expected {a!r}\nreceived {b!r}')
                        break
                raise ValueError('answer mismatch')
            passed += 1
        if len(actual) != passed + 1 or actual[-1]:
            raise ValueError('trailing output')
        reason = 'complete'
    except Exception as error:
        reason = f'failed {error}'
        raise
    finally:
        scope = 'limits' if pressure else f'through {stage}'
        if stage == 13 and engine != 'rust':
            scope += f' threads={width} slots=2'
        print(f'{engine} {scope} expected {len(answers)} completed {passed} '
              f'missing {len(answers)-passed} results {sum(a.count(chr(10))-1 for a in answers[:passed])} {reason}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['native', 'interpreter', 'rust'])
    parser.add_argument('--through', type=int, choices=range(1, 14), required=True)
    parser.add_argument('--pressure', action='store_true', help='run only large boundary cases')
    parser.add_argument('--threads', type=int, choices=[1,2,4], default=1)
    args = parser.parse_args()
    check(args.engine, args.through, args.pressure, args.threads)
