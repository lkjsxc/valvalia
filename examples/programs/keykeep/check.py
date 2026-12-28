"""Run from the repository root. Compare the complete output, including errors."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import time

import fixtures
import loopback
import speed
import ownership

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
    command = [COMPILER, 'run', HERE / 'main.vva', '--engine', options.engine,
               '--grant', 'input', '--grant', 'out']
    if options.speed_only:
        speed.measure(command, model, work, run, compare)
        return
    if options.through >= 13:
        loopback.check(COMPILER, options.engine, model, work, run, compare)
    if options.through >= 12:
        ownership.check(COMPILER, options.engine, work)
    cases = list(fixtures.cases(options.through))
    script = b''.join(data for _, data in cases)
    expected = work / 'expected'
    expected.write_bytes(run([model], script))
    start = time.monotonic()
    actual = run(command, script)
    elapsed = time.monotonic() - start
    compare('replies', expected.read_bytes(), actual)
    if options.through >= 9:
        recovery(command, model, work)
    if options.through >= 10:
        rewrite(command, model, work)
    if options.through >= 11:
        speed.measure(command, model, work, run, compare)
    if options.mutation:
        mutation(command, model, work)
    print(f'{options.engine} through {options.through}, {len(cases)} cases, '
          f'{len(list(fixtures.splits()))} splits, {len(actual)} bytes, {elapsed:.3f}s complete')


def disk_command(command, root):
    root.mkdir()
    disk = command.copy()
    disk[2] = HERE / 'durable.vva'
    return disk + ['--grant', f'files={root.resolve()}']


def after(model, setup, reads):
    initial = run([model], setup)
    both = run([model], setup + reads)
    compare('oracle setup', initial, both[:len(initial)])
    return both[len(initial):]


def recovery(command, model, work):
    base, batch, reads, prefix, tail = fixtures.recovery_rows()
    before = fixtures.commands(*base)
    full = before + fixtures.commands(*batch)
    probes = fixtures.commands(*reads)
    expected = run([model], full)
    journal = prefix + tail
    memory = fixtures.packet(10) + full + fixtures.packet(11)
    compare('memory log', expected + journal, run(command, memory))

    root = work / 'recovery'
    disk = disk_command(command, root)
    compare('initial file replies', expected, run(disk, full))
    original = root / '0.aof'
    compare('append log', journal, original.read_bytes())
    old = after(model, before, probes)
    new = after(model, full, probes)
    if old == new:
        raise ValueError('tail has no observable effect')

    # File zero loads at process startup. Open a new independent file and
    # construct a fresh server for each subsequent byte cut.
    script = bytearray(probes)
    replies = bytearray(new)
    paths = [(original, journal)]
    for cut in range(len(tail) + 1):
        slot = cut + 1
        path = root / f'{slot}.aof'
        path.write_bytes(prefix + tail[:cut])
        script.extend(fixtures.packet(10, str(slot).encode()) + probes)
        complete = cut == len(tail)
        replies.extend(new if complete else old)
        paths.append((path, journal if complete else prefix))
    want = work / 'recovery.expected'
    want.write_bytes(replies)
    compare('tail recovery', want.read_bytes(), run(disk, script))
    suffix = b''.join(fixtures.record(row) for row in reads)
    for path, recovered in paths:
        compare(path.name, recovered + suffix, path.read_bytes())

    bad = root / '999.aof'
    damaged = prefix + fixtures.record(('BAD', 'k'))
    bad.write_bytes(damaged)
    compare('corrupt record', b'-CORRUPT %d\r\n' % (len(prefix) + 8),
            run(disk, fixtures.packet(10, b'999') + probes))
    compare('preserved on refusal', damaged, bad.read_bytes())
    print(f'log {len(journal)} bytes, {len(tail)+1} cuts, {len(paths)} repaired or '
          'intact files checked after append, corruption refused')


def rewrite(command, model, work):
    setup, during, later, reads = fixtures.rewrite_streams()
    begin, publish = fixtures.packet(12), fixtures.packet(13)
    # First exit with an incomplete draft. All acknowledged changes should
    # still be available from the primary log, including the successful EXEC.
    interrupted = work / 'interrupted'
    disk = disk_command(command, interrupted)
    prior = setup + during
    compare('interruption', run([model], prior), run(disk, setup + begin + during))
    draft = interrupted / '.keykeep-rewrite'
    if not draft.exists() or not draft.stat().st_size:
        raise ValueError('expected incremental draft writes before publication')
    old_size = (interrupted / '0.aof').stat().st_size
    compare('restart with stale draft', after(model, prior, reads),
            run(disk, begin + publish + reads))
    if draft.exists():
        raise ValueError('published rewrite left its draft behind')

    root = work / 'rewritten'
    disk = disk_command(command, root)
    history = prior + later
    actual = run(disk, setup + begin + during + publish + later)
    compare('commands during rewrite', run([model], history), actual)
    live = (root / '0.aof').read_bytes()
    if len(live) >= old_size or b'obsolete-' in live or b'@REMOVED' not in live:
        raise ValueError('expected compact live state and retained removal trace')
    if not live.endswith(fixtures.record(('APPEND', 'new', '-after'))):
        raise ValueError('post-publication write missing from new file')
    want = work / 'rewrite.expected'
    want.write_bytes(after(model, history, reads))
    compare('rewritten file after restart', want.read_bytes(), run(disk, reads))
    print(f'rewrite interrupted and published, old {old_size} bytes, '
          f'published with later writes {len(live)} bytes, {want.stat().st_size} reply bytes')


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
    parser.add_argument('--through', type=int, choices=range(1, 14), required=True)
    parser.add_argument('--mutation', action='store_true')
    parser.add_argument('--speed-only', action='store_true')
    args = parser.parse_args()
    Path('target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir='target') as directory:
        check(args, Path(directory))
