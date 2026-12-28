"""Independent image construction and differential event checks."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
from fixtures import reference, speed, ownership, schedules

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIX = HERE / 'fixtures'
COMPILER = os.environ['VALVALIA_COMPILER']


def run(cmd, data=b'', timeout=180):
    p = subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                       timeout=timeout, check=True)
    return p.stdout


def compare(name, got, want):
    if got != want:
        n = next((i for i, (x, y) in enumerate(zip(got, want)) if x != y),
                 min(len(got), len(want)))
        raise SystemExit(f'{name} byte {n}: {got[n:n+120]!r} != {want[n:n+120]!r}')


def mutant(cmd, work, model, images):
    script = b'audit\ntorn.img\n'
    expected = run([model, images], script)
    compare('torn oracle', expected, b'audit torn.img\nok\n')
    compare('original', run(cmd, script), expected)
    root = work / 'mutant'
    root.mkdir()
    for module in HERE.glob('*.vva'):
        shutil.copyfile(module, root / module.name)
    source = root / 'journal.vva'
    predicate = 'word(raw, 126) == 1 + checksum(&raw[..126])'
    text = source.read_text()
    if text.count(predicate) != 1:
        raise SystemExit('missing unique checksum predicate')
    source.write_text(text.replace(predicate, 'true'))
    wrong = cmd.copy()
    wrong[2] = root / 'main.vva'
    got = run(wrong, script)
    compare('specific mutant failure', got, b'audit torn.img\ndouble 0 1 2\nleak 1\n')
    if got == expected:
        raise SystemExit('checksum mutant escaped')
    print('original and oracle ok, checksum mutant rejected:', got.splitlines()[1:])


def check(args, work):
    script = '\n\n'.join((FIX / f'{n:02}').read_text().strip()
                          for n in range(1, min(10, args.through) + 1)) + '\n'
    model = work / 'model'
    run(['rustc', '--edition=2021', FIX / 'model.rs', '-o', model])
    expected = work / 'expected'
    answer = b''
    images = work / 'images'
    images.mkdir()
    if args.through >= 10:
        reference.damaged(images)
    for section in script.strip().split('\n\n'):
        rust = run([model, images], section.encode())
        if section.startswith('verify\n'):
            log = section.splitlines()[1:]
            assert len(log) == 40
            trace, logical, main, cache = reference.replay(log, images)
            compare('Rust sync states', logical, rust)
            answer += trace
        else:
            answer += rust
    expected.write_bytes(answer)
    cmd = [COMPILER, 'run', HERE / 'main.vva', '--engine', args.engine,
           '--grant', 'files=' + str(images), '--grant', 'input', '--grant', 'out']
    if args.mutant:
        if args.through < 10:
            raise SystemExit('mutant requires stage 10')
        mutant(cmd, work, model, images)
        return
    got = run(cmd, script.encode())
    compare('stdout', got, expected.read_bytes())
    if args.through >= 9:
        compare('main', (images / 'main.img').read_bytes(), main)
        compare('cache', (images / 'cache.img').read_bytes(), cache)
        print(f'{trace.count(b"cut ")} recovery cuts')
    blocks = bytearray(192)
    for line in (FIX / '01').read_text().splitlines()[1:]:
        op, bid, seed = line.split()
        if op == 'write':
            off = int(bid) * 64
            blocks[off:off+64] = bytes(int(seed) ^ i for i in range(64))
    compare('blocks.img', (images / 'blocks.img').read_bytes(), blocks)
    if args.through >= 11:
        job = (FIX / '11').read_bytes()
        expected_speed = run([model], job)
        (work / 'expected-speed').write_bytes(expected_speed)
        speed.measure(run, compare, COMPILER, HERE / 'main.vva', args.engine,
                      job.split(b'\n', 1)[1], expected_speed)
    if args.through >= 12:
        ownership.check(FIX, work, COMPILER, args.engine)
    if args.through >= 13:
        schedules.check(run, compare, COMPILER, HERE, work, model, args.engine, args.observe)
    print(f'{args.engine} through {args.through} complete, {got.count(bytes([10]))} rows')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 14), required=True)
    parser.add_argument('--mutant', action='store_true')
    parser.add_argument('--observe', action='store_true')
    args = parser.parse_args()
    if args.observe and (args.engine != 'native' or args.through != 13 or args.mutant):
        parser.error('--observe requires native --through 13')
    (ROOT / 'target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
        check(args, Path(tmp))
