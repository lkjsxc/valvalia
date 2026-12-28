"""Replay the sealed helper, effect controls and independently admitted edits."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from derive import COMPILER, digest
from reader import Unit
from replay import SPECIMENS, same
from single_check import ADVANCE, MARK, PULL, RANGE, ROUTES, SEARCH, audit

HERE = Path(__file__).resolve().parent
# Anchor the request indices to the reviewed unedited unit. The reader
# checks each changed program independently under the same requests.
BASE_IR = '645179e7632c2b899386d57aadd74c9c21f8571807da8e7cf89c53ab521e1b80'
ROWS = 10 * 4 * 2 + 3
TRAP = b'single.vva:60: R0005 assertion failed\n'
EXPECTED = {'claims': 15, 'renamed_checks': 12, 'admissions': 7, 'engine_runs': 14,
            'standalone': 7, 'output_rows': 3 * (6 * ROWS + 12)}


def output(logged=False, reordered=False, trap=False):
    rows = []
    for mode in range(10):
        for n in range(4):
            for key in range(2):
                if trap and (mode, n, key) == (1, 2, 0):
                    return ''.join(rows).encode()
                used = mode not in (7, 9) and n > int(mode == 6)
                unused = 12 if mode in (4, 5) else 10 + key + (2 if mode in (2, 3) else 0)
                result = int(key == int(mode == 6)) if used else unused
                env = mode == 8
                prefix = '1' + ('2' if mode == 6 else '') + '3' + ('4' if env else '')
                effects = ('6' if used else '') + ('7' if env else '')
                end = '5' if used else '8'
                loop = prefix + ('9' if mode == 9 else '') + '5' + effects + end
                if not logged:
                    start = '1' if mode in (0, 2, 4) else '19' if mode == 9 else '4' if env else ''
                    candidate = start + effects + ('' if used else '8')
                elif mode == 9:
                    candidate = '19358'
                elif reordered and used and mode in (0, 1, 6):
                    candidate = prefix + '556'
                else:
                    candidate = loop
                rows.append(f'{mode} {n} {key} {result} {result} {loop} {candidate}\n')
    rows += ['search 0 11 11\n', 'search 1 10 21\n', 'search 2 10 31\n']
    return ''.join(rows).encode()


def rewrite(ir, transform):
    # Function numbers come from declaration order. Preserve names, numeric
    # call targets, raw locations and every unrelated byte unless edited.
    lines = iter(ir.splitlines())
    result = []
    number = 0
    for line in lines:
        if not line.startswith('fn '):
            result.append(line)
            continue
        body = [line]
        for row in lines:
            if row == 'endfn':
                break
            body.append(row)
        result.extend(transform(number, body))
        result.append('endfn')
        number += 1
    return '\n'.join(result) + '\n'


def variant(ir, kind):
    def edit(number, rows):
        if kind == 'renamed' and number != 17:
            rows[0] = re.sub(r'^fn "[^"]+"', f'fn "opaque_{number}"', rows[0])
        if kind == 'remint' and number == 46:
            index = rows.index('@25:9 struct 5 3 4')
            rows[index:index+1] = ['@25:9 call 6 32 4', '@25:9 call 7 70 6', '@25:9 struct 5 3 7']
            rows[7:7] = ['local "$" 2 let', 'local "$" 20 let']
        if kind == 'order' and number == 41:
            start = rows.index('@60:1 borrow 22 mut 4')
            before = rows.index('@60:1 read 16 copy 2')
            same(rows[start+1], '@60:1 call 23 106 22')
            rows[before:start+2] = rows[start:start+2] + rows[before:start]
        if kind == 'large' and number == 40:
            rows[rows.index('@29:47 int 3 1')] = '@29:47 int 3 2'
        return rows
    edited = rewrite(ir, edit)
    same(edited != ir, True)
    return edited


def observe(ir):
    # Log completions of actual numeric calls. No observations inside the
    # opaque predicate or its environment. Those effects already log themselves.
    unit = Unit(ir)
    sites = {}
    for req in ROUTES.values():
        root = unit.functions[req.root]
        sites[req.root] = (root.arity - 1, {RANGE: 1, ADVANCE: 2, req.factory: 3})
        sites[req.consumer] = (1, {PULL: 5})

    def insert(number, rows):
        if number not in sites:
            return rows
        log, targets = sites[number]
        fn = unit.functions[number]
        same(fn.locals[log], 29)
        pos = 1 + len(fn.locals)
        decls, ops = rows[:pos], []
        local = len(fn.locals)
        for row in rows[pos:]:
            ops.append(row)
            line, op, *a = row.split()
            if op != 'call' or int(a[1]) not in targets:
                continue
            digit = targets[int(a[1])]
            decls += [f'local "$" {ty} let' for ty in (29, 7, 0)]
            ops += [f'{line} read {local} copy {log}', f'{line} int {local+1} {digit}',
                    f'{line} call {local+2} {MARK} {local} {local+1}', f'{line} drop {local+2}']
            local += 3
        return decls + ops
    return rewrite(ir, insert)


def replay(compiler, work, counts):
    same(digest(compiler), COMPILER)
    print('directory', work, 'compiler', COMPILER)
    for name in [*SPECIMENS, 'single.vva', 'paired.vva', 'single_replay.py', 'single_check.py',
                 'reader.py', 'replay.py', 'derive.py', 'observe.py', 'expand.py', 'library.json']:
        path = HERE / name
        print('input', name, digest(path))
        if name in SPECIMENS:
            same(digest(path), SPECIMENS[name])
        if path.suffix == '.vva':
            shutil.copyfile(path, work / name)

    def run(*args, want=b'', trap=False):
        result = subprocess.run(args, cwd=work, capture_output=True)
        same((result.returncode, result.stderr), (1, TRAP) if trap else (0, b''))
        if want is not None:
            same(result.stdout, want)
        return result.stdout

    flags = ['--no-store', '--inline-limit', '0']
    ir = run(compiler, 'ir', 'paired.vva', *flags, want=None).decode()
    same(sha256(ir.encode()).hexdigest(), BASE_IR)
    flags.append('--no-library')
    variants = {kind: variant(ir, kind) for kind in ('renamed', 'remint', 'order', 'large')}
    units = {'paired': ir, **variants, 'logged': observe(ir), 'order_logged': observe(variants['order'])}
    for kind, text in units.items():
        path = work / f'{kind}.vvair'
        path.write_text(text)
        run(compiler, 'check', path.name, *flags)
        print('admitted', kind, digest(path))
        counts['admissions'] += 1

    def expect(unit, key, verdict, fragment, variant='paired'):
        status, why = audit(unit, key)
        print(variant, key, status, why)
        same(status, verdict)
        same(fragment in why, True)
        counts['claims'] += 1

    base, renamed = Unit(ir), Unit(variants['renamed'])
    special = {'with_drop': ('unknown', 'unused capture cleanup'), 'eager': ('unknown', 'effect in pull'),
               'early': ('accepted', 'either answer'), 'late': ('refused', 'second callback')}
    for key in [*ROUTES, *SEARCH]:
        expect(base, key, *special.get(key, ('accepted', 'empty')))
        same(audit(renamed, key), audit(base, key))
        counts['renamed_checks'] += 1
    expect(Unit(variants['remint']), 'ready', 'refused', 'replacement owner', 'remint')
    expect(Unit(variants['order']), 'first', 'refused', 'call order expected', 'order')
    expect(Unit(variants['large']), 'first', 'refused', 'unexpected take limit 2', 'large')

    for kind in units:
        filename = f'{kind}.vvair'
        trap = kind == 'large'
        want = output('logged' in kind, 'order' in kind, trap)
        for engine in ('interpreter', 'native'):
            stdout = run(compiler, 'run', filename, *flags, '--grant', 'out',
                         '--engine', engine, want=want, trap=trap)
            (work / f'{kind}.{engine}.txt').write_bytes(stdout)
            counts['engine_runs'] += 1
            counts['output_rows'] += stdout.count(b'\n')
        exe = work / f'{kind}.elf'
        run(compiler, 'build', filename, *flags, '--grant', 'out', '-o', exe.name)
        if trap:
            # The standalone entry has only Stdout, so its trap follows the rows.
            result = subprocess.run([exe], cwd=work, capture_output=True)
            same((result.returncode, result.stderr, result.stdout), (1, b'', want + TRAP))
            stdout = want
        else:
            stdout = run(exe, want=want)
        counts['standalone'] += 1
        counts['output_rows'] += stdout.count(b'\n')
        print(kind, 'both engines and standalone', len(want.splitlines()), 'rows',
              TRAP.decode().strip() if trap else 'normal', 'ELF', digest(exe))
    same(dict(counts), EXPECTED)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python3 -B single_replay.py COMPILER')
    counts = Counter()
    result = 'failed'
    try:
        Path('target').mkdir(exist_ok=True)
        work = Path(tempfile.mkdtemp(dir='target', prefix='single-')).resolve()
        replay(Path(sys.argv[1]).resolve(), work, counts)
        result = 'complete'
    except Exception as error:
        result = f'failed {error!r}'
        raise
    finally:
        print('expected', EXPECTED, 'completed', dict(counts), result)
