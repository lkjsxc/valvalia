"""Compile and run a working twin before checking each targeted refusal."""
from dataclasses import dataclass
import subprocess


@dataclass
class Pair:
    name: str
    source: str
    good: str
    bad: str
    code: str
    rust_code: str
    rust: str = ""
    rust_good: str = ""
    rust_bad: str = ""


PAIRS = [
    Pair("forge", """mod gate {
    pub sealed struct Thresholds { low: usize, high: usize }
    impl Thresholds {
        pub fn new() -> Self { Self { low: 1, high: 43 } }
        pub fn span(&self) -> usize { self.high - self.low }
    }
}
fn value() -> usize {
    let t = gate::Thresholds::new();
    t.span()
}
""", "gate::Thresholds::new()", "gate::Thresholds { low: 43, high: 1 }",
         "E_SEAL", "E0451"),
    Pair("escape", """fn first(input: &[usize]) -> &usize {
    let capture = vec![42usize];
    &input[0]
}
fn value() -> usize { *first(&[42usize]) }
""", "&input[0]", "&capture[0]", "E_BORROW", "E0515"),
    Pair("clear", """fn value() -> usize {
    let mut runs = vec![42usize];
    let sample = &runs[0];
    let saved = *sample;
    runs.clear();
    saved
}
""", "    saved\n", "    *sample\n", "E_BORROW", "E0502"),
    Pair("move", """struct Batch { frames: Vec<usize> }
fn consume(b: Batch) -> usize { b.frames[0] }
fn value() -> usize {
    let batch = Batch { frames: vec![21usize] };
    let answer = consume(batch);
    answer + answer
}
""", "answer + answer", "answer + consume(batch)", "E_MOVE", "E0382"),
    Pair("alias", """struct Decoder { count: usize }
fn step(d: &mut Decoder) -> usize {
    d.count += 1;
    d.count
}
fn value() -> usize {
    let mut a = Decoder { count: 20 };
    let mut b = Decoder { count: 20 };
    let (x,y) = par { step(&mut a), step(&mut b) };
    x + y
}
""", "step(&mut b)", "step(&mut a)", "E_BORROW", "E0499"),
    Pair("join", """fn value() -> usize {
    let (worker, local) = std::task::spawn(|| 21usize, || 21usize);
    worker.join() + local
}
""", "worker.join() + local", "local + local", "E_OBLIGATION", "",
         """fn value() -> usize {
    std::thread::scope(|s| {
        let worker = s.spawn(|| 21usize);
        let local = 21usize;
        worker.join().unwrap() + local
    })
}
""", "worker.join().unwrap() + local", "local + local"),
]


def sources(p, bad):
    vva = p.source
    rust = p.rust or p.source.replace("sealed struct", "struct")
    if p.name == "forge":
        # Public fields isolate E_SEAL from the ordinary privacy diagnostic.
        # Rust models the closest corresponding boundary with private fields.
        vva = vva.replace("low: usize, high: usize", "pub low: usize, pub high: usize")
    if p.name == "alias":
        rust = rust.replace("let (x,y) = par { step(&mut a), step(&mut b) };", """
    let (x,y) = std::thread::scope(|s| {
        let worker = s.spawn(|| step(&mut a));
        let y = step(&mut b);
        (worker.join().unwrap(), y)
    });""")
    if bad:
        assert vva.count(p.good) == rust.count(p.rust_good or p.good) == 1
        vva = vva.replace(p.good, p.bad)
        rust = rust.replace(p.rust_good or p.good, p.rust_bad or p.bad)
    return (vva+'fn main() -> usize { value() }\n',
            rust+'fn main() { println!("{}", value()); }\n')


def attempt(args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=45)


SITES = {
    "forge": "9:13", "escape": "1:1", "clear": "5:5", "move": "6:22",
    "alias": "9:42", "join": "1:1",
}


def exercise(engine, compiler, flags, tmp):
    done = 0
    folder = tmp / "mistakes"
    folder.mkdir(exist_ok=True)
    for p in PAIRS:
        for bad in (False, True):
            stem = folder / (p.name + ("_bad" if bad else "_ok"))
            vva = stem.with_suffix(".vva")
            rust = stem.with_suffix(".rs")
            a,b = sources(p,bad)
            vva.write_text(a)
            rust.write_text(b)
            r = attempt(["rustc","--edition=2021","-A","warnings",rust,"-o",stem])
            v = attempt([compiler,"run",vva,*flags,"--engine",engine])
            rust_ok = not bad or not p.rust_code
            if rust_ok and not r.returncode:
                r = attempt([stem])
            for name,proc,ok,code in [("Rust",r,rust_ok,p.rust_code),("valvalia",v,not bad,p.code)]:
                diag = proc.stderr.decode()
                if ok:
                    if proc.returncode or proc.stdout != b"42\n":
                        raise RuntimeError(f"{name} {stem.name} expected 42: {diag} {proc.stdout!r}")
                else:
                    first = diag.splitlines()[0] if diag else ""
                    print(name,stem.name,first,flush=True)
                    if name == "valvalia" and f"{vva.name}:{SITES[p.name]}: {code} " not in first:
                        raise RuntimeError(f"unrelated refusal of {p.name}: {first}")
                    if proc.returncode != 1 or proc.stdout or code not in first:
                        raise RuntimeError(f"{name} {stem.name} expected {code}: {diag}")
                done += 1
    return done
