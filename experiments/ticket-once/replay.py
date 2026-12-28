"""Replay the source requests, ordinary controls, traces and admitted IR edits."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

from derive import compiler, digest, proposal
from expand import expand
from observe import instrument
from reader import Unit, audit

HERE = Path(__file__).resolve().parent
SPECIMENS = {
    'cargo.vva': 'a93e5aa1f062c04dfd62c8d44f901cd4dc630e70205d2a76797a68ed78416718',
    'pending.vva': 'd0cee5f528d41b1cc34a6fc0dd9180e1e7aee303ac7dc4e0f1e223aee61fd28d',
    'permit.vva': 'bf880e205b4963a1932aca46368f84b903bd61ce1a7dfc404ff6ad7dbad273af',
    'replies.vva': '9432ef18f2a37d9677fde6fc3358cb2d4c764b5913ca350fa74b2ae3e1ce48fc',
}
# Entry, scalar, required verdict and a distinguishing part of the reason.
CASES = {
    'study': ('study_case', 0, 'accepted', 'item predicate end'),
    'stow': ('stow_case', 1012, 'accepted', 'end (range'),
    'reply': ('reply_case', 1012, 'accepted', 'end (range'),
    'last': ('last_case', 1, 'accepted', 'advance_cursor'),
    'hand': ('hand_case', 112, 'accepted', 'item predicate end'),
    'short': ('short_case', 1, 'refused', "saw ['item', 'predicate']"),
    'forged': ('forged_case', 12, 'refused', 'ticket passed to #'),
    'truncated': ('truncated_case', 0, 'refused', 'needs 2 predicate calls'),
    'dynamic': ('dynamic_case', 1, 'unknown', 'dynamic take bound'),
    'shadow': ('shadow_case', 0, 'refused', 'unrelated take'),
    'before': ('before', 10, 'accepted', 'filter bound 1'),
    'after': ('after', 31, 'refused', 'filter may inspect 4 inputs'),
    'zero': ('zero', 0, 'accepted', 'filter bound 0'),
    'late_zero': ('late_zero', 0, 'accepted', 'filter bound 0'),
    'one_output': ('one_output', 11, 'accepted', 'filter bound 1'),
    'late_match': ('late_match', 11, 'refused', 'filter may inspect 4 inputs'),
    'forced_true': ('forced_case', 1, 'refused', 'expected original predicate result'),
}
TRACE_NAMES = {'fresh', 'resumed', 'none'}
ROWS = 4 * len(TRACE_NAMES) * 2
EXPECTED = {'claims': len(CASES) + len(TRACE_NAMES) + 2, 'engine_runs': 2 * (len(CASES) + 4),
            'trace_rows': 4 * ROWS, 'standalone': len(CASES) + 4}


def same(actual, expected):
    if actual != expected:
        raise AssertionError(f'got {actual!r}, expected {expected!r}')


def trace_bytes(logged):
    lines = []
    for n in range(4):
        for mode in range(3):
            for key in range(2):
                occupied = mode != 2 and n > mode
                outcome = int(mode == key) if occupied else 10 + key
                full = '12' + ('3' if mode == 1 else '') + '47' + ('5067' if occupied else '8') + '9'
                raw = '1' + ('506' if occupied else '8') + '9'
                lines.append(f'{n} {mode} {key} {outcome} {outcome} {full} {full if logged else raw}\n')
    return ''.join(lines).encode()


def changed(ir, fn, before, after):
    start = ir.index(f'fn "{fn.name}" ')
    end = ir.index('\nendfn', start)
    body = ir[start:end]
    same(body.count(before), 1)
    return ir[:start] + body.replace(before, after) + ir[end:]


def replay(opts, work, counts):
    run = compiler(opts.compiler, opts.pace, work)
    print('directory', work, 'compiler', digest(opts.compiler))
    for path in sorted(HERE.iterdir()):
        if path.suffix in ('.py', '.vva', '.json'):
            print('input', path.name, digest(path))
    for name, expected in SPECIMENS.items():
        same(digest(HERE / name), expected)
    requests = (HERE / 'requests.vva').read_text()
    released, approved = proposal(requests, HERE, work, run)
    same(set(approved), {'study', 'stow', 'reply', 'last'} | TRACE_NAMES)
    same({v for v, _ in approved.values()}, {'accepted'})
    same(released, (work / 'cases.vva').read_text())
    for suffix in ('vva', 'vvair'):
        (work / f'cases.{suffix}').rename(work / f'approved.{suffix}')
    print('released', digest(work / 'approved.vva'), digest(work / 'approved.vvair'))

    source = requests + (HERE / 'controls.vva').read_text() + (HERE / 'driver.vva').read_text()
    blocked, advice = proposal(source, HERE, work, run)
    same(blocked, None)
    same(set(advice), set(CASES) | TRACE_NAMES)
    same((work / 'cases.vva').read_text().startswith(released), True)
    print('mixed expansion withheld', digest(work / 'cases.vva'), digest(work / 'cases.vvair'))

    def expect(name, answer, status, fragment):
        print(name, *answer)
        same(answer[0], status)
        same(fragment in answer[1], True)
        counts['claims'] += 1

    for name, (_, _, status, fragment) in CASES.items():
        expect(name, advice[name], status, fragment)
    for name in sorted(TRACE_NAMES):
        expect(name, advice[name], 'accepted', 'end (range')
    print('source verdicts', dict(Counter(v for v, _ in advice.values())))

    def exercise(file, entry, want):
        traces = entry == 'traces'
        flags = ['--entry', entry, '--no-library'] + (['--grant', 'out'] if traces else [])
        for engine in ('interpreter', 'native'):
            output = run('run', file, '--engine', engine, *flags)
            same(output, want)
            counts['engine_runs'] += 1
            if traces:
                counts['trace_rows'] += ROWS
                (work / f'{file}.{engine}.txt').write_bytes(output)
        exe = work / f'{file}.{entry}.elf'
        run('build', file, '-o', exe.name, *flags)
        same(subprocess.check_output([exe], cwd=work), want if traces else b'')
        counts['standalone'] += 1
        print(file, entry, 'both', f'{ROWS} rows' if traces else want.decode().strip(), 'ELF', digest(exe))

    for entry, scalar, _, _ in CASES.values():
        exercise('cases.vvair', entry, f'{scalar}\n'.encode())
    exercise('cases.vvair', 'traces', trace_bytes(False))
    ir = (work / 'cases.vvair').read_text()
    unit = Unit(ir)
    study = next(c for c in expand(source)[1] if c.name == 'study')

    def admit(name, text):
        (work / name).write_text(text)
        same(run('check', name, '--no-library'), b'')
        print('admitted', name, digest(work / name))

    admit('logged.vvair', instrument(ir))
    exercise('logged.vvair', 'traces', trace_bytes(True))
    print((work / 'logged.vvair.native.txt').read_text(), end='')

    # Neither IR edit changes the written request. The ordinary checker
    # admits both. Keep all other sites, signatures and indices fixed.
    fn = unit.functions[unit.names['study']]
    other = changed(ir, fn, f'call 19 {unit.names["equal"]} 17 18',
                    f'call 19 {unit.names["unequal"]} 17 18')
    admit('retarget.vvair', other)
    expect('retarget', audit(Unit(other), study), 'refused', 'ticket passed to #')
    exercise('retarget.vvair', 'study_case', b'1\n')

    pull = next(unit.functions[int(a[1])] for _, op, *a in fn.ops
                if op == 'call' and int(a[1]) != unit.names['equal'] and unit.role(int(a[1])) == 'next')
    edited = changed(ir, pull, '@358:30 int 2 0', '@358:30 int 2 1')
    admit('guard.vvair', edited)
    expect('changed take guard', audit(Unit(edited), study), 'unknown', 'unrecognized body')
    exercise('guard.vvair', 'study_case', b'12\n')
    same(dict(counts), EXPECTED)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('compiler', type=Path)
    ap.add_argument('--pace', type=Path)
    opts = ap.parse_args()
    counts = Counter()
    result = 'failed'
    try:
        Path('target').mkdir(exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix='ticket-', dir='target')).resolve()
        replay(opts, work, counts)
        result = 'complete'
    except subprocess.CalledProcessError as e:
        result = f'failed command {e.cmd} exit {e.returncode}'
        return e.returncode
    except Exception as e:
        result = f'failed {e!r}'
        raise
    finally:
        print('expected', EXPECTED, 'completed', dict(counts), result)
    return 0


if __name__ == '__main__':
    sys.exit(main())
