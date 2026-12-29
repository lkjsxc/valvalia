"""Compare every complete response, including error locations and record ends."""
import argparse
from oracle import grid
from speed import sample
import mistakes
import workers
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / 'target'
FIX = HERE / 'fixtures'
V = Path(os.environ['VALVALIA_COMPILER']).resolve()
FLAGS = ['--no-store', '--library-dir', V.parent / 'library']
GRANTS = ['--grant', 'args', '--grant', 'out']


def call(cmd, timeout=180):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout)
    if p.returncode or p.stderr:
        raise RuntimeError(f'{cmd[:4]} exit {p.returncode}\n{p.stderr.decode()}\n{p.stdout[:500]!r}')
    return p.stdout


def fixture(name):
    return ((FIX / f'{name}.in').read_text(), (FIX / f'{name}.out').read_text())


def cases(stage):
    yield fixture('decode')
    if stage >= 10:
        yield fixture("resume")
        yield ("resume 0 line a cr start a a 1 advance retry", "error 11 suffix\n")
        yield ("resume 1 line a cr start a a 5 advance retry 4 advance", "error 12 order\n")
        yield ("resume 1 line a cr start a a 1 advance", "error 11 missing\n")
    if stage >= 9:
        yield fixture("cuts")
        for name, count in (("compare", 4), ("deadlines", 5), ("cuts", 9)):
            script, out = fixture(name)
            for cut in range(count + 1):
                yield script.replace("compare", f"batch {cut}", 1), out
        yield ("batch 1 line l cr start l l", "error 2 cut\n")
    if stage >= 8:
        yield fixture("compare")
        yield fixture("deadlines")
        yield ("compare byte a keep 0 0 byte b cr 0 0 start a b 0 byte 13",
               "difference none\nprofile a\nleft 13@1\nbyte 1 13 queued\n"
               "profile b\nleft 10@1\nbyte 1 10 queued\n")
    if stage >= 7:
        yield fixture("switch")
        yield ("trace line l cr start l 0 select q", "error 9 unknown\n")
        yield ("decode line l cr start l 0 select l 0 back",
               "line l cr\nstart l\n1 0 select l\n2 0 back\n")
    if stage >= 6:
        yield fixture("audit")
    if stage >= 5:
        for name in ("restart", "control", "expiry", "first"):
            yield fixture(name)
        yield ("trace byte b keep 1 1 start b 0 read 3 1000000 advance",
               "left\nwait 1 0 3 minimum 1\n")
        yield ("trace byte b keep 0 1000000 start b 1000000 read 1",
               "left\nwait 1 1000000 1 first by 2000000\n")
    if stage >= 4:
        yield fixture("minimum")
        yield ("trace byte a keep 512 0 start a 0 byte 1 0 byte 2 0 read 1 0 read 2",
               "read 3 0 0 minimum 1@1\nleft 2@2\nwait 4 0 2 minimum 2\n")
    if stage >= 3:
        yield fixture("lines")
        yield ("trace line l keep start l 0 read 4 1 byte 13 2 advance",
               "left\nrecords\nedit 13@2\nwait 1 0 4 line\n")
    if stage >= 2:
        yield fixture("immediate")
        yield ("trace byte mapped cr 0 0 start mapped 0 byte 13 0 byte 10 0 read 4",
               "read 3 0 0 immediate 10@1 10@2\nleft\n")
    yield ('decode line a keep start a', 'line a keep\nstart a\n')
    prefix = 'decode line a keep start a '
    for arg, loc, why in [
        ('', 1, 'missing'), ('bad', 1, 'operation'), ('decode what', 2, 'profile'),
        ('decode line !', 3, 'name'), ('decode line a bad', 4, 'translation'),
        ('decode line a keep byte a', 6, 'duplicate'), ('decode start a', 3, 'unknown'),
        ('decode byte a cr -1 0', 5, 'decimal'), ('decode byte a cr 1 1000001', 6, 'range'),
        (prefix + '0 read 0', 9, 'size'), (prefix + '0 read 513', 9, 'range'),
        (prefix + '0 byte 256', 9, 'range'), (prefix + '0 byte', 9, 'missing'),
        (prefix + '0 stop', 8, 'command'), (prefix + '1 advance 0 advance', 9, 'order'),
        (prefix + '1000001 advance', 7, 'range'), (prefix + '9' * 30, 7, 'range'),
        ('decode ' + ''.join(f'line p{i} cr ' for i in range(17)), 50, 'catalog'),
        (prefix + '0 advance ' * 513, 1031, 'commands'), ('a' * 8193, 0, 'length')
    ]:
        yield arg, f'error {loc} {why}\n'


def compare(cmd, tests):
    got = call([*cmd, *(s for s, _ in tests)]).decode()
    match_frames(got, tests)


def match_frames(got, tests):
    expected = ''.join(out + '.\n' for _, out in tests)
    if got != expected:
        frames = got.split('\n.\n')
        for i, (arg, out) in enumerate(tests):
            if i >= len(frames) or frames[i] + '\n' != out:
                actual = frames[i][:700] if i < len(frames) else 'missing'
                raise AssertionError((i, arg[:300], out[:700], actual))
        raise AssertionError(f'bad framing {got[-100:]!r}')


def run(engine, stage, tmp):
    tests = list(cases(stage))
    rust = tmp / 'witness'
    call(['rustc', '--edition=2021', HERE / 'witness.rs', '-o', rust])
    compare([rust], tests)
    compare([V, 'run', HERE / 'main.vva', *FLAGS, '--engine', engine, *GRANTS, '--'], tests)
    if stage >= 6:
        matrix = []
        for line in (True, False):
            group = list(grid(line))
            assert len(group) == 625
            compare([rust], group)
            matrix.extend(group)
        data = call([V, 'run', HERE / 'grid.vva', *FLAGS, '--engine', engine,
                     '--grant', 'out'], timeout=600)
        match_frames(data.decode(), matrix)
        tests.extend(matrix)
    if stage >= 11:
        for kind in (engine, 'rust'):
            values = sample(kind, tmp, 12, call, V, FLAGS, HERE)
            assert len(values) == 8
        print('cut costs and outputs matched for 8/8 cases and Rust')
    if stage >= 12:
        mistakes.verify(engine, tmp, call, V, FLAGS, HERE)
    count = len(tests)
    if stage >= 13:
        count += workers.verify(engine, rust, tmp, call, compare, fixture, V, FLAGS, GRANTS, HERE)
        workers.damaged(engine, tmp, compare, V, FLAGS, GRANTS, HERE)
    print(f'complete {engine} through {stage}, {count}/{count} scripts with Rust')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        run(args.engine, args.through, Path(tmp))
