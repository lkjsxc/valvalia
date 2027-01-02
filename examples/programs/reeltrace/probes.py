"""One independent positive and one single-edit negative per ownership rule."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path('target/reeltrace/probes')

CASES = {
    'seal': ('''mod package {
    pub sealed enum Dest { Boxed(usize) }
    impl Dest {
        pub fn checked(n: usize) -> Self { Self::Boxed(n) }
        pub fn key(&self) -> usize { match self { Dest::Boxed(n) => *n } }
    }
}
fn example() -> usize {
    let d = package::Dest::checked(3);
    d.key()
}
''', 'Dest::checked(3)', 'Dest::Boxed(3)', 3, 'E_SEAL', 'E0603'),
    'escape': ('''fn example() -> usize {
    let manifest = String::from("Ink");
    let name = manifest.as_str();
    let size = name.len();
    drop(manifest);
    size
}
''', '    size\n', '    name.len()\n', 3, 'E_BORROW', 'E0505'),
    'splice': ('''struct Roll { labels: Vec<usize> }
fn splice(a: Roll, b: Roll) -> usize { a.labels.len() + b.labels.len() }
fn reel() -> Roll { Roll { labels: vec![1usize] } }
fn example() -> usize {
    let a = reel();
    let n = splice(a, reel());
    n + splice(reel(), reel())
}
''', 'n + splice(reel(),', 'n + splice(a,', 4, 'E_MOVE', 'E0382'),
    'inventory': ('''struct Run { end: usize }
struct Inventory { runs: Vec<Run> }
fn example() -> usize {
    let saved = Inventory { runs: vec![Run { end: 3 }] };
    let run = &saved.runs[0];
    let n = run.end;
    drop(saved);
    n
}
''', '    n\n', '    run.end\n', 3, 'E_BORROW', 'E0505'),
    'page': ('''struct Page { rows: Vec<usize> }
fn receive(p: Page) -> usize { p.rows.len() }
fn example() -> usize {
    let p = Page { rows: vec![2usize] };
    let n = receive(p);
    n + receive(Page { rows: vec![1usize] })
}
''', 'receive(Page { rows: vec![1usize] })', 'receive(p)', 2, 'E_MOVE', 'E0382'),
    'join': ('''fn example() -> usize {
    let (answer, local) = std::task::spawn(|| 3usize, || 2usize);
    answer.join() + local
}
''', ' + local', ' + answer.join()', 5, 'E_MOVE', 'E0382'),
}


SITES = {
    'seal': ('9:13', 'sealed representation'),
    'escape': ('5:10', 'manifest conflicts with shared borrow held by name'),
    'inventory': ('7:10', 'saved conflicts with shared borrow held by run'),
    'splice': ('7:16', 'a is uninitialized or moved'),
    'page': ('6:17', 'p is uninitialized or moved'),
    'join': ('3:21', 'answer is uninitialized or moved'),
}


def source(case, rust, bad):
    text, old, new, result, code, rust_code = CASES[case]
    if rust:
        if case == 'seal':
            # Rust control uses a private variant under a public wrapper.
            text = '''mod package {
    enum Inner { Boxed(usize) }
    pub struct Dest(Inner);
    impl Dest {
        pub fn checked(n: usize) -> Self { Self(Inner::Boxed(n)) }
        pub fn key(&self) -> usize { match self.0 { Inner::Boxed(n) => n } }
    }
}
fn example() -> usize {
    let d = package::Dest::checked(3);
    d.key()
}
'''
            new = 'Dest(package::Inner::Boxed(3))'
        elif case == 'join':
            text = '''fn example() -> usize {
    std::thread::scope(|scope| {
        let answer = scope.spawn(|| 3usize);
        let local = 2usize;
        answer.join().unwrap() + local
    })
}
'''
            new = ' + answer.join().unwrap()'
        text += 'fn main() { println!("{}", example()); }\n'
    else:
        text += 'fn main() -> usize { example() }\n'
    if text.count(old) != 1:
        raise ValueError(case)
    return text.replace(old, new) if bad else text


def run(engine, case, bad):
    rust = engine == 'rust'
    variant = 'bad' if bad else 'good'
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / f'{case}_{variant}.{"rs" if rust else "vva"}'
    path.write_text(source(case, rust, bad))
    if rust:
        cmd = ['rustc', '--edition', '2024', str(path), '-o', str(path.with_suffix(''))]
    else:
        compiler = Path(os.environ['VALVALIA_COMPILER'])
        cmd = [str(compiler), 'run', str(path), '--no-store', '--library-dir',
               str(compiler.parent / 'library'), '--engine', engine]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    err = proc.stderr
    if bad:
        code = CASES[case][5 if rust else 4]
        if proc.returncode <= 0 or proc.stdout or code not in err:
            raise ValueError((cmd, proc.returncode, proc.stdout, err))
        site, reason = SITES[case]
        if not rust and (not err.startswith(f'{path}:{site}: {code} ') or reason not in err.splitlines()[0]):
            raise ValueError(err)
        if rust and f'error[{code}]' not in err:
            raise ValueError(err)
        print(err.splitlines()[0])
    else:
        if proc.returncode:
            raise ValueError((cmd, err))
        got = subprocess.check_output([cmd[-1]], text=True, timeout=10) if rust else proc.stdout
        if got != f'{CASES[case][3]}\n':
            raise ValueError((cmd, got))
        print(got.strip())
    print(engine, case, variant, 'expected 1 completed 1 missing 0 results 1 complete')


if __name__ == '__main__':
    if len(sys.argv) == 2:
        for key in CASES:
            run(sys.argv[1], key, False)
            run(sys.argv[1], key, True)
        print(sys.argv[1], 'ownership expected 12 completed 12 results 12 missing 0 complete')
    else:
        run(sys.argv[1], sys.argv[2], sys.argv[3] == 'bad')
