"""Both compilers consume the same left and right sides of each pair."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parent / 'fixtures' / 'ownership'
CASES = {
    'compact': ('E0502', 'E_BORROW'),
    'alias': ('E0499', 'E_BORROW'),
    'range': ('E0597', 'E_BORROW'),
    'reply': ('E0515', 'E_BORROW'),
    'log': ('E0382', 'E_MOVE'),
}


def invoke(command):
    return subprocess.run(command, capture_output=True, text=True, timeout=60)


def check(compiler, engine, work):
    failures = []
    for name, (rust_error, vva_error) in CASES.items():
        bad = ROOT / f'{name}_bad.vva'
        good = ROOT / f'{name}_ok.vva'
        rust = ['rustc', '--edition=2021', '-Awarnings', '--out-dir', work]
        rust_bad = invoke([*rust, '--emit=metadata', bad])
        vva_bad = invoke([compiler, 'check', bad])
        rust_ok = invoke([*rust, good])
        vva_ok = invoke([compiler, 'run', good, '--engine', engine])
        errors = re.findall(r'error\[(E\d+)\]', rust_bad.stderr)
        diagnostic = vva_bad.stdout + vva_bad.stderr
        sites = re.findall(r'\w+_bad.vva:(\d+:\d+): (E_\w+)', diagnostic)
        print(f'{name} Rust {errors} valvalia {sites} twins '
              f'{rust_ok.returncode}/{vva_ok.returncode}', flush=True)
        if rust_bad.returncode <= 0 or errors != [rust_error]:
            failures.append(f'{bad} expected Rust {rust_error}\n{rust_bad.stderr}')
        if vva_bad.returncode <= 0 or not sites or sites[0][1] != vva_error:
            failures.append(f'{bad} expected valvalia {vva_error}\n{diagnostic}')
        if rust_ok.returncode or vva_ok.returncode:
            failures.append(f'{good} twin failed\n{rust_ok.stderr}\n{vva_ok.stderr}')
        elif invoke([work / good.stem]).returncode:
            failures.append(f'{good} Rust twin failed its assertion')
    if failures:
        raise ValueError('\n'.join(failures))
    print(f'{engine} {len(CASES)} paired rejections and {len(CASES)} passing twins complete',
          flush=True)
