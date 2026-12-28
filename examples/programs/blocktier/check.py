"""Independent image construction and differential event checks."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
from fixtures import reference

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


def check(args, work):
    script = '\n\n'.join((FIX / f'{n:02}').read_text().strip()
                          for n in range(1, args.through + 1)) + '\n'
    model = work / 'model'
    run(['rustc', '--edition=2021', FIX / 'model.rs', '-o', model])
    expected = work / 'expected'
    answer = b''
    images = work / 'images'
    images.mkdir()
    for section in script.strip().split('\n\n'):
        rust = run([model], section.encode())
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
    print(f'{args.engine} through {args.through} complete, {got.count(bytes([10]))} rows')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 10), required=True)
    (ROOT / 'target').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
        check(parser.parse_args(), Path(tmp))
