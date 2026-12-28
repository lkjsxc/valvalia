"""Compile a private expansion and release it only after all requests pass."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from expand import expand
from reader import Unit, audit

COMPILER = '394f737633c9156967fd28b4564626aa364ebafd3f56d01846bc95f5672455e4'
MODULES = ('cargo.vva', 'permit.vva', 'pending.vva', 'replies.vva')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compiler(path, pace, cwd):
    if digest(path) != COMPILER:
        raise ValueError('this experiment requires the compiler listed in README.md')
    command = [str(path.resolve())]
    if pace:
        command = [sys.executable, str(pace.resolve()), *command]

    def run(*args):
        return subprocess.check_output([*command, *args, '--no-store', '--inline-limit', '0'], cwd=cwd)
    return run


def proposal(source, root, work, run):
    for name in MODULES:
        if (root / name).is_file():
            shutil.copyfile(root / name, work / name)
    candidate, claims = expand(source)
    (work / 'cases.vva').write_text(candidate)
    ir = run('ir', 'cases.vva')
    (work / 'cases.vvair').write_bytes(ir)
    run('check', 'cases.vvair', '--no-library')
    unit = Unit(ir.decode())
    verdicts = {c.name: audit(unit, c) for c in claims}
    released = candidate if all(v == 'accepted' for v, _ in verdicts.values()) else None
    return released, verdicts


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('compiler', type=Path)
    ap.add_argument('source', type=Path)
    ap.add_argument('--pace', type=Path)
    opts = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        run = compiler(opts.compiler, opts.pace, work)
        result, verdicts = proposal(opts.source.read_text(), opts.source.parent, work, run)
        for name, (status, reason) in verdicts.items():
            print(name, status, reason, file=sys.stderr)
        if result is None:
            return 1
        sys.stdout.write(result)
        return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)
    except ValueError as e:
        sys.exit(str(e))
