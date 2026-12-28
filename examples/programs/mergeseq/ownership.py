"""Check the shared Rust subset and one probe against the real arena."""
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PAIRS = {
    'cursor': ('9:15: E_BORROW doc conflicts with shared borrow', 'E0502'),
    'exclusive': ('4:17: E_BORROW replica conflicts with exclusive borrow', 'E0499'),
    'moved': ('7:13: E_MOVE op.path', 'E0382'),
    'snapshot': ('6:16: E_BORROW replica conflicts with shared borrow', 'E0597'),
    'schedule': ('2:19: E_BORROW log conflicts with shared borrow', 'E0597'),
}


def reject(cmd, reason):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    output = result.stdout + result.stderr
    if result.returncode <= 0 or reason not in output:
        raise AssertionError((cmd, reason, result.returncode, output))


def check(compiler, engine, root):
    tmp = Path(root)
    binary = tmp / 'rust-test'
    rust = ['rustc', '--edition=2021', '-o', binary]
    for name, (diagnostic, code) in PAIRS.items():
        directory = HERE / 'ownership'
        bad = directory / f'{name}_bad.vva'
        good = directory / f'{name}_ok.vva'
        reject([compiler, 'check', bad], diagnostic)
        reject([*rust, bad], f'error[{code}]')
        subprocess.run([*rust, good], timeout=45, check=True)
        subprocess.run([binary], timeout=10, check=True)
        subprocess.run([compiler, 'run', good, '--engine', engine], timeout=45, check=True)
        print(name, code, diagnostic, 'twin ran', flush=True)

    for path in HERE.glob('*.vva'):
        shutil.copy(path, tmp)
    probe = tmp / 'cursor_probe.vva'
    subprocess.run([compiler, 'run', probe, '--engine', engine], timeout=45, check=True)
    source = probe.read_text()
    fresh = 'let mut resumed = bookmark.resume(&doc);'
    assert source.count(fresh) == 1
    probe.write_text(source.replace(fresh, 'let mut resumed = cursor;'))
    reject([compiler, 'check', probe], 'E_BORROW doc conflicts with shared borrow held by cursor.doc')
    print('real buffered integration rejected for live cursor, fresh cursor ran', flush=True)
