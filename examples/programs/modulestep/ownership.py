"""The same tiny source is checked as valvalia and as Rust 2021."""
from pathlib import Path
import subprocess


# The last two lines in each function are exchanged for the refusal.
PAIRS = {
    'body': ('''fn body(bytes: &[u8]) -> &[u8] { &bytes[1..] }
pub fn main() {
    let bytes = vec![0u8, 11];
    let code = body(&bytes);
    assert_eq!(code[0], 11);
    drop(bytes);
}''', 'E0505'),
    'host': ('''fn host(memory: &mut [u8]) { memory[0] = 1; }
pub fn main() {
    let mut memory = vec![0u8; 8];
    let first = &mut memory[..];
    first[0] = 2;
    host(&mut memory);
}''', 'E0499'),
    'label': ('''struct Label { depth: usize }
pub fn main() {
    let mut frames = vec![Label { depth: 0 }];
    let target = &frames[0];
    assert_eq!(target.depth, 0);
    frames.pop();
}''', 'E0502'),
    'grow': ('''fn grow(bytes: &mut Vec<u8>) { bytes.resize(65536, 0); }
pub fn main() {
    let mut memory = vec![7u8; 4];
    let slice = &memory[1..];
    assert_eq!(slice[0], 7);
    grow(&mut memory);
}''', 'E0502'),
    'instance': ('''struct Instance { memory: Vec<u8> }
fn call(vm: &Instance) { assert_eq!(vm.memory[0], 1); }
fn consume(vm: Instance) { drop(vm); }
pub fn main() {
    let vm = Instance { memory: vec![1u8] };
    call(&vm);
    consume(vm);
}''', 'E0382'),
}


def verify(compiler, rust, out):
    for name, (text, rust_code) in PAIRS.items():
        lines = text.splitlines()
        for good in [True, False]:
            if not good:
                lines[-3], lines[-2] = lines[-2], lines[-3]
            path = Path(out) / (name + ('_ok' if good else '_bad') + '.vva')
            path.write_text('\n'.join(lines) + '\n')
            for label, command in [('rust', [rust, '--edition=2021', '--emit=metadata',
                                             '--out-dir', out, path]),
                                   ('valvalia', [compiler, 'check', path])]:
                result = subprocess.run(command, capture_output=True, text=True, timeout=15)
                log = result.stdout + result.stderr
                path.with_suffix('.' + label).write_text(log)
                if (result.returncode == 0) != good:
                    raise SystemExit(f'{label} unexpected verdict for {path}\n{log}')
                if not good:
                    print(label, name, log.splitlines()[0])
                    if label == 'rust' and rust_code not in log:
                        raise SystemExit(log)
                    if label == 'valvalia':
                        site = {'instance': '7:10: E_MOVE', 'label': '5:5: E_BORROW'}
                        expected = site.get(name, '5:10: E_BORROW')
                        if f'{path}:{expected}' not in log:
                            raise SystemExit(log)
    print('PASS 5 ownership refusals and 5 passing twins on both compilers')
