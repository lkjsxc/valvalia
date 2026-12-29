"""One successful operation next to each invalid one."""
import subprocess


# name, correct code, edit, valvalia diagnostic, Rust diagnostic
CASES = [
    ('dropped', """fn first<'a>(image: &'a [usize]) -> &'a [usize] {
    &image[..2]
}
pub fn main() -> usize { first(&[7,8])[0] }
""", ('    &image', '    let temp = image.to_vec();\n    &temp'), 'E_BORROW', 'E0515'),
    ('compact', """pub fn main() -> usize {
    let mut image = vec![7usize,8,9];
    let row = &image[..2];
    let saved = row[0];
    image.remove(0);
    saved
}
""", ('    saved\n', '    row[0]\n'), 'E_BORROW', 'E0502'),
    ('swap', """fn exchange(a: &mut usize, b: &mut usize) {
    let tmp = *a; *a = *b; *b = tmp;
}
pub fn main() -> usize {
    let mut pixels = [7usize,8];
    let (a,b) = pixels.split_at_mut(1);
    exchange(&mut a[0], &mut b[0]);
    pixels[1]
}
""", ('&mut b[0]', '&mut a[0]'), 'E_BORROW', 'E0499'),
    ('moved', """pub fn main() -> usize {
    let log = vec![7usize];
    let received = log;
    received[0]
}
""", ('received[0]', 'log[0]'), 'E_MOVE', 'E0382'),
    ('shared', """fn write(row: &mut [usize]) { row[0] = 7; }
pub fn main() -> usize {
    let mut a = [0usize];
    let mut b = [0usize];
    par { write(&mut a), write(&mut b) };
    a[0]
}
""", ('write(&mut b)', 'write(&mut a)'), 'E_BORROW', 'E0499'),
    ('grant', """fn emit(out: &mut Stdout) { out.write(b"7\\n"); }
fn step() {}
pub fn main(mut out: Stdout) {
    par { step(), step() };
    emit(&mut out);
}
""", ('par { step(), step() };\n    emit(&mut out);',
      'par { emit(&mut out), step() };'), 'E_AUTHORITY', None),
]


def rust_check(source, expected, work):
    source = source.replace('pub fn main()', 'fn value()')
    if 'par {' in source:
        left, right = source.split('par { ')[1].split(' };')[0].split(', ')
        source = source.replace(f'par {{ {left}, {right} }};',
                                f'std::thread::scope(|s| {{ s.spawn(|| {left}); {right}; }});')
    path = work / 'twin.rs'
    path.write_text(source+'fn main(){assert_eq!(value(),7);}\n')
    result = subprocess.run(['rustc', '--edition=2021', path, '-o', work / 'twin'],
                            capture_output=True, timeout=60)
    if expected:
        if not result.returncode or f'error[{expected}]'.encode() not in result.stderr:
            raise ValueError(result.stderr)
    else:
        result.check_returncode()
        subprocess.run([work / 'twin'], check=True, timeout=10)


def check(compiler, flags, engine, work):
    sites = {"dropped": "1:1", "compact": "5:5", "swap": "7:25",
             "moved": "4:5", "shared": "5:32", "grant": "4:5"}
    for name, good, (old, new), code, rust in CASES:
        assert good.count(old) == 1
        bad = good.replace(old, new)
        path = work / (name+'.vva')
        args = [compiler, 'run', path, *flags, '--engine', engine]
        if name == 'grant':
            args.extend(['--grant', 'out'])
        if rust:
            rust_check(good, None, work)
            rust_check(bad, rust, work)
        path.write_text(good)
        twin = subprocess.run(args, capture_output=True, timeout=60)
        if twin.returncode or twin.stdout != b'7\n':
            raise ValueError((name, twin.stdout, twin.stderr))
        path.write_text(bad)
        result = subprocess.run(args, capture_output=True, timeout=60)
        expected = f"{name}.vva:{sites[name]}: {code} ".encode()
        if not result.returncode or result.stdout or expected not in result.stderr:
            raise ValueError((name, result.stdout, result.stderr))
        print('refused', name, result.stderr.decode().splitlines()[0], 'twin 7', rust, flush=True)
    print('ownership complete 6/6 pairs, Rust 5/5')
