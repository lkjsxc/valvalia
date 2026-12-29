"""Every negative must fail at the intended site. Run its positive control first."""
import subprocess

# vva code, line:column, diagnostic detail, Rust code (where shared).
CASES = {
    'escape': ('E_BORROW', '2:1', 'local conflicts with shared borrow', 'E0515'),
    'audit': ('E_BORROW', '5:5', 'catalog conflicts with shared borrow', 'E0502'),
    'alias': ('E_BORROW', '6:33', 'active conflicts with exclusive borrow', 'E0499'),
    'move': ('E_MOVE', '5:5', 'queue is uninitialized or moved', 'E0382'),
    'join': ('E_MOVE', '4:20', 'reply is uninitialized or moved', 'E0382'),
    'stream': ('E_AUTHORITY', '31:25', 'par cannot transfer capabilities', None),
}


def rust_body(name, text):
    if name == 'join':
        text = text.replace('std::task::spawn(|| 1usize, || 2usize)',
                            '(scope.spawn(|| 1usize), 2usize)')
        text = text.replace('reply.join()', 'reply.join().unwrap()')
        text = text.replace('-> usize {', '-> usize { std::thread::scope(|scope| {')
        text = text.rstrip() + ') }\n'
    return ('#![allow(unused)]\n' + text.replace('fn main()', 'fn witness()') +
            'fn main() { assert_eq!(witness(), 3); }\n')


def reject(cmd, reason):
    p = subprocess.run(cmd, capture_output=True, timeout=30)
    message = p.stderr.decode() + p.stdout.decode()
    if p.returncode != 1 or reason not in message:
        raise RuntimeError(f'{cmd[:4]} expected {reason}, got {p.returncode}: {message}')
    return message


def verify(engine, tmp, invoke, compiler, flags, here):
    for name, (code, location, detail, rust_code) in CASES.items():
        good = here / 'refusals' / f'{name}_ok.vva'
        bad = good.with_name(f'{name}.vva')
        extra = ['--grant', 'out'] if name == 'stream' else []
        data = invoke([compiler, 'run', good, *flags, '--engine', engine, *extra])
        assert data == (b'ok' if extra else b'3\n'), (name, data)
        site = 'library/task.vva' if extra else bad.name
        reject([compiler, 'check', bad, *flags], f'{site}:{location}: {code} {detail}')
        if rust_code is not None:
            src = tmp / 'case.rs'
            binary = tmp / 'case'
            cmd = ['rustc', '--edition=2021', src, '-o', binary]
            src.write_text(rust_body(name, good.read_text()))
            invoke(cmd)
            invoke([binary])
            src.write_text(rust_body(name, bad.read_text()))
            reject(cmd, f'error[{rust_code}]')
    print('mistakes 6/6 and passing twins, Rust 5/5 and passing twins')
