"""Check identical sources with rustc and valvalia."""
import re
import subprocess


def check(fix, work, compiler, engine):
    tests = (fix / '12').read_text().splitlines()
    if len(tests) != 5:
        raise SystemExit('incomplete ownership manifest')
    for line in tests:
        name, code, rust_code = line.split()
        good = fix / 'loans' / f'{name}_ok.vva'
        bad = fix / 'loans' / f'{name}.vva'
        binary = work / 'witness'
        rust = ['rustc', '--edition=2021', '--crate-name', 'loan', '-o', binary]
        subprocess.run(rust + [good], check=True, timeout=20)
        subprocess.run([binary], check=True, timeout=10)
        subprocess.run([compiler, 'run', good, '--engine', engine],
                       check=True, timeout=30)
        r = subprocess.run(rust + [bad], capture_output=True, text=True, timeout=20)
        if r.returncode != 1 or f'error[{rust_code}]' not in r.stderr:
            raise SystemExit(f'{name}: expected Rust {rust_code}, got {r.stderr}')
        v = subprocess.run([compiler, 'check', bad], capture_output=True,
                           text=True, timeout=30)
        first = (v.stderr + v.stdout).splitlines()
        diagnostic = first[0] if first else 'no diagnostic'
        if v.returncode <= 0 or not re.search(
                rf'{name}\.vva:\d+:\d+: {code} ', diagnostic):
            raise SystemExit(f'{name}: expected {code}, got {diagnostic}')
        print(f'{engine} {name} twin ran, rustc {rust_code}, '
              f'{diagnostic.split("/")[-1]}', flush=True)
