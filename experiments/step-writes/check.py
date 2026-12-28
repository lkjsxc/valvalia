"""Generate checked IR, run both engines, and compare independent expectations."""
import argparse
from collections import Counter
from dataclasses import replace
import hashlib
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile

import audit
import join
import loans

HERE = Path(__file__).resolve().parent
LIMITER = '5d8b67e690dc054541211c1f22abb4f434cd199d8d0567962e31bf3a62ad3327'
PASS = 'accepted'
AMBIGUOUS = 'unknown multiple roots at f27@60:9 > f2@9:26'
# Expected first result with all entries admitted. The zero policy also
# refuses nonzero inputs at the selected call, before looking at its writes.
# IR, entry, return, numeric target, call, phase inputs, first result
SLOTS = [
    ('slots', 'clean0', 10, 24, 'f5@72:5', '00000', PASS),
    ('slots', 'hidden0', 10, 24, 'f5@72:5', '00000', 'refused arg4 0->2 at f24@29:13 > f3@10:23'),
    ('slots', 'clean1', 10, 24, 'f5@72:5', '00001', 'refused arg4 1->1 at f24@32:13 > f2@9:26'),
    ('slots', 'hidden1', 10, 24, 'f5@72:5', '00001', 'refused arg4 2->1 at f24@30:13'),
    ('slots', 'clean2', 10, 24, 'f5@72:5', '00002', 'refused arg4 2->1 at f24@32:13 > f2@9:26'),
    ('slots', 'hidden2', 10, 24, 'f5@72:5', '00002', 'refused arg4 2->2 at f24@29:13 > f3@10:23'),
    ('slots', 'resume0', 2, 26, 'f6@78:5', '0', PASS),
    ('slots', 'resume1', 2, 26, 'f6@78:5', '1', PASS),
    ('slots', 'resume2', 2, 26, 'f6@78:5', '2', PASS),
    ('slots', 'equal', 2, 28, 'f19@103:5', '0', 'refused arg0 0->0 at f28@48:9'),
    ('slots', 'whole', 2, 29, 'f20@109:5', '0', 'refused arg0 0->2 at f29@53:9'),
    ('slots', 'left', 4, 27, 'f7@85:5', '00', AMBIGUOUS),
    ('slots', 'right', 4, 27, 'f7@85:5', '00', AMBIGUOUS),
    ('unique', 'right', 4, 27, 'f7@85:5', '00', PASS),
    ('mixed', 'left', 4, 27, 'f7@85:5', '01', AMBIGUOUS),
    ('mixed', 'right', 4, 27, 'f7@85:5', '01', AMBIGUOUS),
    ('second', 'right', 4, 27, 'f7@85:5', '01', 'refused arg1 1->1 at f27@60:9 > f2@9:26'),
    ('helper', 'clean0', 10, 24, 'f5@72:5', '00000', 'refused arg1 0->2 at f24@23:9 > f2@9:26'),
    ('field', 'clean0', 10, 24, 'f5@72:5', '00000', 'refused arg4 0->2 at f24@27:9'),
]
# Call time, available before and after each store, last refill before the call.
CLAIMS = [(0, '221', 0), (1, '110', 0), (4, '00', 0), (5, '010', 0),
          (25, '021', 5), (35, '121', 25)]
# (entries, write verdicts, rejected summaries), including both matrices and joins.
EXPECTED = (len(SLOTS) + 2 + 36 + 4, len(SLOTS) * 2 + len(CLAIMS) * 3 + 72 + 8, 6)


def same(observed, expected):
    if observed != expected:
        raise AssertionError(f'expected {expected!r}, got {observed!r}')


def change(text, old, new):
    same(text.count(old), 1)
    return text.replace(old, new)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Preserve choose and its call exactly. Observe both slots after prepare,
# before resume can hide which was written. The low digits are the final pair.
CASES = list(product(range(3), range(3), (True, False)))
CHOOSE, WATCH = 4, 46
STORE = ('f46@60:9', 'f2@9:26')


def entry_name(a, b, first):
    return f'case{a}{b}_{str(first).lower()}'


def matrix_source():
    source = change((HERE / 'slots.vva').read_text(), 'b: &mut Slot, first: bool) {',
                    'b: &mut Slot, first: bool) -> i64 {')
    source = change(source, '''        a.resume();
        b.resume();''', '''        let seen = a.value() * 10 + b.value();
        a.resume();
        b.resume();
        seen * 100 + a.value() * 10 + b.value()''')
    source += '''
fn observe(a: u8, b: u8, first: bool) -> i64 {
    let mut x = Slot::new(a);
    let mut y = Slot::new(b);
    Slot::ambiguous(&mut x, &mut y, first)
}
'''
    for a, b, first in CASES:
        source += (f'pub fn {entry_name(a, b, first)}() -> i64 '
                   f'{{ observe({a}u8, {b}u8, {str(first).lower()}) }}\n')
    return source


def check_choices(out, compiler, execute, counts):
    src = out / 'matrix.vva'
    src.write_text(matrix_source())
    print(src.name, digest(src))
    original = compiler('ir', src.name).decode()
    swapped = change(original, '@13:16 borrow 4 mut 0 deref', '@13:16 borrow 4 mut 1 deref')
    swapped = change(swapped, '@13:27 borrow 6 mut 1 deref', '@13:27 borrow 6 mut 0 deref')

    def reject(candidate, reason):
        # Select true even when the omitted or forged arm is false.
        try:
            audit.replay(text, 'case01_true', WATCH, 'all', summary=candidate)
        except loans.Rejected as exc:
            same(str(exc), reason)
            print(name, 'rejected summary', reason)
            counts['rejected summaries'] += 1
        else:
            raise AssertionError(f'accepted bad summary: {candidate}')

    same(len(CASES), 18)
    for name, text in [('matrix', original), ('swapped', swapped)]:
        ir = out / f'{name}.vvair'
        ir.write_text(text)
        same(compiler('check', ir.name, '--no-library'), b'')
        print(ir.name, digest(ir))
        _, functions = audit.parse(text)
        same([row for row in functions[WATCH].code if row[0] == '@59:17'],
             [['@59:17', 'call', '6', '4', '3', '4', '5']])
        summary = loans.derive(functions, CHOOSE)
        reverse = name == 'swapped'
        same(summary.function, CHOOSE)
        same(summary.arms, (loans.Arm(2, True, 0, int(reverse)),
                            loans.Arm(2, False, 0, int(not reverse))))
        print(name, summary)
        if not reverse:
            initial = summary
            yes, no = summary.arms
            reject(replace(summary, arms=(yes,)), 'incomplete guards')
            reject(replace(summary, arms=(yes, no, yes)), 'overlapping guards')
            reject(replace(summary, arms=(yes, replace(no, leaf=1))), 'wrong return leaf')
            reject(replace(summary, arms=(yes, replace(no, selector=1))), 'wrong guard')
            reject(replace(summary, arms=(yes, replace(no, origin=0))),
                   'guard False returns arg1, claimed arg0')
        else:
            reject(initial, 'guard True returns arg1, claimed arg0')

        for a, b, first in CASES:
            entry = entry_name(a, b, first)
            index = 0 if first != reverse else 1
            old = (a, b)[index]
            seen = (1, b) if index == 0 else (a, 1)
            expected = 1000 * seen[0] + 100 * seen[1] + 22
            [unknown] = execute(name, entry, expected, WATCH, 'all')
            same(unknown.path[-1], 'f21@118:5')
            same(unknown.inputs, ((a, 0), (b, 0), int(first)))
            same(unknown.writes[0], (unknown.path + STORE, None, None, None))
            same(unknown.verdict('all'), 'unknown multiple roots at ' + ' > '.join(STORE))
            counts['unknown'] += 1

            result, [call] = audit.replay(text, entry, WATCH, 'all', summary=summary)
            same((result, call.path, call.inputs), (expected, unknown.path, unknown.inputs))
            same(call.writes[0], (call.path + STORE, index, old, 1))
            same(call.writes[1:], unknown.writes[1:])
            # Each resume increments its own phase until two.
            same([(i, x, y) for _, i, x, y in call.writes[1:]],
                 [(i, x, x + 1) for i, phase in enumerate(seen) for x in range(phase, 2)])
            verdict = call.verdict('all')
            same(verdict, PASS if old == 0 else
                 f'refused arg{index} {old}->1 at ' + ' > '.join(STORE))
            counts[verdict.split()[0]] += 1
            print(' ', call.path, call.inputs, 'union unknown', f'verified arg{index}', verdict)


# Each observation contains the pairs after the first and second preparations
# and after the driver resumes both slots. The expected write targets are
# independent of the origin summary and of the observed values.
REPEAT = 'refused arg0 1->1 at f33@122:9 > f2@9:26'
JOINS = {
    'join': [(True, 1, 0, '011122', PASS), (False, 0, 1, '101122', PASS)],
    'repeat': [(True, 0, 0, '101022', REPEAT), (False, 0, 1, '101122', PASS)],
}


def check_joins(out, compiler, execute, counts):
    target = 33
    slots = (HERE / 'slots.vva').read_text()
    body = (HERE / 'join.vva').read_text()
    mutated = change(body, 'prepare(&mut b.phase)', 'prepare(&mut a.phase)')
    for name, fragment in [('join', body), ('repeat', mutated)]:
        src, ir = out / f'{name}.vva', out / f'{name}.vvair'
        src.write_text(slots + fragment)
        ir.write_bytes(compiler('ir', src.name))
        same(compiler('check', ir.name, '--no-library'), b'')
        print(src.name, digest(src), ir.name, digest(ir))
        text = ir.read_text()
        if name == 'join':
            original = text
        else:
            changed = change(original, 'source "join.vva"', 'source "repeat.vva"')
            same(text, change(changed, '@116:21 borrow 4 mut 1 deref field 0',
                              '@116:21 borrow 4 mut 0 deref field 0'))

        # Analyze the method once, before supplying either entry. Erasure
        # keeps each phase pair intact and forgets just its selector value.
        result = join.analyze(text, target)
        same((result.branch, result.choose, result.origins),
             ('f33@115:9', 'f33@121:17', {True: 0, False: 1}))
        print(name, result.branch, result.choose, result.origins)
        summary = loans.derive(audit.parse(text)[1], CHOOSE)
        for row, (flag, first, second, digits, expected) in zip(result.rows, JOINS[name], strict=True):
            before, after = tuple(map(int, digits[:2])), tuple(map(int, digits[2:4]))
            same((row.guard, row.phases), (flag, before))
            initial_site = 'f33@116:13' if flag else 'f33@118:13'
            same(row.first, ((initial_site, 'f2@9:26'), first, 0, 1))
            step = result.second(row)
            same(step, (('f33@122:9', 'f2@9:26'), second, before[second], 1))
            same(step.apply(row.phases), after)
            same(result.verdict(row), expected)
            erased = replace(row, guard=None)
            same(result.targets(erased), {0, 1})
            same(result.second(erased), None)
            unknown = result.verdict(erased)
            same(unknown, 'unknown multiple roots at f33@122:9 > f2@9:26')

            entry = 'when_true' if flag else 'when_false'
            [call] = execute(name, entry, int(digits), target, 'zero', summary=summary)
            same(call.path[-1], 'f21@130:16')
            same(call.inputs, ((0, 0), (0, 0), int(flag)))
            same(call.writes, [(call.path + path, arg, old, new)
                               for path, arg, old, new in (row.first, step)])
            same(call.verdict('zero'), expected)
            print(' ', digits, row, step, expected, 'erased', unknown)
            counts[expected.split()[0]] += 1
            counts['unknown'] += 1


def verify(options, out, counts):
    command = [options.compiler.resolve()]
    if options.pace:
        command = [sys.executable, options.pace.resolve(), *command]

    def compiler(*args):
        return subprocess.check_output([*command, *args, '--no-store'], cwd=out)

    print('artifacts', out, 'compiler', digest(options.compiler))
    for name in ('audit.py', 'check.py', 'join.py', 'join.vva', 'loans.py', 'limiter.vva', 'claims.vva'):
        print(name, digest(HERE / name))
    same(digest(HERE / 'limiter.vva'), LIMITER)
    bucket = (HERE / 'limiter.vva').read_text() + (HERE / 'claims.vva').read_text()
    over = change(bucket, '        self.available = self.cap.min',
                  '        if now == 25 { self.available = self.cap + 1; }\n'
                  '        self.available = self.cap.min')
    for name, source in [('slots', (HERE / 'slots.vva').read_text()), ('bucket', bucket), ('over', over)]:
        src = out / f'{name}.vva'
        src.write_text(source)
        (out / f'{name}.vvair').write_bytes(compiler('ir', src.name))
        print(src.name, digest(src))
    slots = (out / 'slots.vvair').read_text()
    unique = change(slots, '@13:27 borrow 6 mut 1 deref', '@13:27 borrow 6 mut 0 deref')
    (out / 'unique.vvair').write_text(change(unique, 'return-leaf 0 bound 0 or 1', 'return-leaf 0 bound 0'))
    mixed = change(slots, '@84:27 int 4 0', '@84:27 int 4 1')
    (out / 'mixed.vvair').write_text(mixed)
    second = change(mixed, '@13:16 borrow 4 mut 0 deref', '@13:16 borrow 4 mut 1 deref')
    (out / 'second.vvair').write_text(change(second, 'return-leaf 0 bound 0 or 1', 'return-leaf 0 bound 1'))
    (out / 'helper.vvair').write_text(change(slots, '@9:31 int 1 1', '@9:31 int 1 2'))
    (out / 'field.vvair').write_text(change(slots, '@27:9 assign 19 4 deref field 1',
                                           '@27:9 assign 19 4 deref field 0'))
    for ir in sorted(out.glob('*.vvair')):
        same(compiler('check', ir.name, '--no-library'), b'')
        print(ir.name, digest(ir))

    def execute(name, entry, expected, target, policy, *, summary=None):
        ir = out / f'{name}.vvair'
        args = [ir.name, '--entry', entry, '--no-library', '--no-opt', '--inline-limit', '0']
        for engine in ('interpreter', 'native'):
            same(compiler('run', *args, '--engine', engine), f'{expected}\n'.encode())
        elf = out / f'{name}-{entry}.elf'
        same(compiler('build', *args, '-o', elf.name), b'')
        same(subprocess.check_output([elf]), b'')
        print(name, entry, f'interpreter=native={expected}', 'build', digest(elf))
        value, calls = audit.replay(ir.read_text(), entry, target, policy, summary=summary)
        same(value, expected)
        counts['entries'] += 1
        return calls

    def verdict(call, target, policy, expected):
        observed = call.verdict(policy)
        print(' ', policy, ' > '.join(call.path), '->', f'f{target}', call.inputs, observed)
        same(observed, expected)
        counts[observed.split()[0]] += 1

    for name, entry, value, target, site, phases, expected in SLOTS:
        [call] = execute(name, entry, value, target, 'all')
        same(call.path[-1], site)
        same(''.join(str(call.inputs[i][0]) for i in call.roots.values()), phases)
        if target in (24, 27):
            same(call.inputs[-1], int(entry.startswith('hidden') or entry == 'left'))
        zero = next((f'refused entry arg{i}={x}' for i, x in enumerate(phases) if x != '0'), expected)
        verdict(call, target, 'zero', zero)
        verdict(call, target, 'all', expected)
        if name == 'slots' and entry == 'clean0':
            # Interleaved live roots, enclosing replace, field loan and join.
            same([(arg, a, b) for _, arg, a, b in call.writes],
                 [(i, 0, 1) for i in range(5)] + [(i, 1, 2) for i in (1, 2, 3, 4, 0)])
        if entry.startswith('resume'):
            same([(a, b) for _, _, a, b in call.writes], [(0, 1), (1, 2)][int(phases):])
        if name == 'slots' and entry == 'hidden0':
            same([(a, b) for _, i, a, b in call.writes if i == 4], [(0, 2), (2, 1), (1, 2)])

    for name in ('bucket', 'over'):
        calls = execute(name, 'main', 1005000010135, 5, 'bucket')
        same(len(calls), len(CLAIMS))
        offset = int(name == 'over')
        for i, (call, (now, trace, last)) in enumerate(zip(calls, CLAIMS)):
            same(call.path, (f'f3@{39+i+offset}:13', f'f2@{33+offset}:16'))
            same(call.inputs, ((int(trace[0]), 2, 5, last), now))
            bad = name == 'over' and now == 25
            if bad:
                trace = '0321'
            same([(a, b) for _, _, a, b in call.writes],
                 [(int(a), int(b)) for a, b in zip(trace, trace[1:])])
            verdict(call, 5, 'bucket', 'refused arg0 0->3 at f5@23:24' if bad else PASS)
            if name == 'bucket':
                verdict(call, 5, 'change', PASS if i >= 3 else
                        f'refused arg0 {trace[0]}->{trace[0]} at f5@23:9')

    check_choices(out, compiler, execute, counts)
    check_joins(out, compiler, execute, counts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--pace', type=Path, help='optional Python command prefix for each compiler invocation')
    options = parser.parse_args()
    counts = Counter()
    status = 'failed'
    try:
        Path('target').mkdir(exist_ok=True)
        out = Path(tempfile.mkdtemp(dir='target', prefix='step-writes-')).resolve()
        verify(options, out, counts)
        verdicts = counts['accepted'] + counts['refused'] + counts['unknown']
        same((counts['entries'], verdicts, counts['rejected summaries']), EXPECTED)
        status = 'complete'
    except Exception as exc:
        status = f'failed {exc}'
        raise
    finally:
        print('expected (entries, verdicts, rejected summaries)', EXPECTED, 'observed', dict(counts), status)
