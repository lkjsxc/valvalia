"""Small paired checks. Each version is a complete compilation unit."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from check import command, HERE, TARGET

# Source, one edit, result, sites and diagnostic codes.
PAIRS = {
    "local": ("""struct Segment { t: usize }
fn retain<'a>(old: &'a Segment) -> &'a Segment {
    let local = Segment { t: 1 };
    old
}
pub fn main() -> usize {
    let s = Segment { t: 4 };
    retain(&s).t
}""", "    old\n", "    &local\n", 4, "E_BORROW", 2, "E0515"),
    "window": ("""pub fn main() -> usize {
    let mut route = vec![4usize, 7];
    let window = &route[..];
    let n = window[0];
    route.push(8);
    n
}""", "    n\n", "    window[0]\n", 4, "E_BORROW", 5, "E0502"),
    "callback": ("""trait Measure { type Value; fn value(&self) -> Self::Value; }
struct Span;
impl Measure for Span { type Value = i64; fn value(&self) -> i64 { 4 } }
struct Flag;
impl Measure for Flag { type Value = bool; fn value(&self) -> bool { true } }
fn group<T: Measure<Value=i64>>(item: &T, key: &dyn Fn(i64) -> usize) -> usize {
    key(item.value())
}
fn seconds(n: i64) -> usize { n as usize }
pub fn main() -> usize { group(&Span, &seconds) }""",
                 "group(&Span,", "group(&Flag,", 4, "E_TRAIT", 6, "E0271"),
    "alias": ("""fn pair(v: &mut [usize]) -> (&mut usize, &mut usize) {
    let (a, b) = v.split_at_mut(1);
    (&mut a[0], &mut b[0])
}
pub fn main() -> usize {
    let mut visits = [1usize, 3];
    let (x, y) = pair(&mut visits[..]);
    *x + *y
}""", "&mut b[0]", "&mut a[0]", 4, "E_BORROW", 3, "E0499"),
    "moved": ("""fn take(events: Vec<usize>) -> usize { events.len() }
pub fn main() -> usize {
    let events = vec![2usize, 3];
    let n = take(events);
    n + n
}""", "n + n", "n + events.len()", 4, "E_MOVE", 5, "E0382"),
    "join": ("""fn attempt(fail: bool) -> Result<usize, usize> {
    let (job, extra) = std::task::spawn(|| 3usize, || 1usize);
    if fail {
        let _answer = job.join();
        return Err(extra);
    }
    Ok(job.join() + extra)
}
pub fn main(threads: Threads) -> usize { attempt(false).unwrap() }""",
             "        let _answer = job.join();", "", 4, "E_OBLIGATION", 5, None),
}


def one(engine, name, bad):
    source, old, new, value, code, line, rust = PAIRS[name]
    assert source.count(old) == 1
    if bad:
        source = source.replace(old, new)
    TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as scratch:
        path = Path(scratch) / (name + ".vva")
        if engine == "rust":
            assert rust is not None
            source = source.replace("pub fn main()", "fn probe()")
            source += '\nfn main() { println!("{}",probe()); }\n'
            args = ["rustc", "--edition=2021", "-A", "warnings", str(path), "-o", str(path.parent / "test")]
        else:
            args = command(engine)
            args[args.index(str(HERE / "main.vva"))] = str(path)
            args = args[:args.index("--grant")]
            if name == "join":
                args += ["--grant", "threads=2"]
        path.write_text(source + "\n")
        result = subprocess.run(args, capture_output=True, text=True, timeout=60)
        if bad:
            expected = f"error[{rust}]" if engine == "rust" else f"{name}.vva:{line}:"
            msg = result.stderr.splitlines()[0] if result.stderr else ""
            assert result.returncode and not result.stdout and expected in msg, result
            if engine != "rust":
                assert f": {code} " in msg, result
            print(engine, name, "reject", msg)
        else:
            assert result.returncode == 0, result
            got = result.stdout
            if engine == "rust":
                got = subprocess.check_output([args[-1]], text=True, timeout=5)
            assert got == f"{value}\n", got
            print(engine, name, "value", value)
    print("expected=1 completed=1 matched=1 missing=0 complete")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", choices=["interpreter", "native", "rust"])
    ap.add_argument("name", choices=list(PAIRS))
    ap.add_argument("form", choices=["good", "bad"])
    args = ap.parse_args()
    one(args.engine, args.name, args.form == "bad")
