"""One changed use in each pair. Adapt only the Rust entry and task boundary."""
import subprocess

CASES = {
    "entry": ("    counts.clear();", "    ();", "E0499"),
    "double": ("queue, &mut queue", "queue, &mut other", "E0499"),
    "local": ("    local.as_str()", "    input", "E0515"),
    "row": ("    let view = rows[0].as_str();", "    let view = rows[0].clone();", "E0502"),
    "moved": ("    batch.len()", "    n", "E0382"),
    "shared": ("        old[0] = 2;", "        let _ = old[0];", "E0596"),
}

RUST_UPDATE = """
fn update<F,G,H>(table: &mut Vec<usize>, worker: F, local: G, commit: H)
where F: FnOnce(&Vec<usize>) -> usize + Send, G: FnOnce(&Vec<usize>) -> usize,
      H: FnOnce(&mut Vec<usize>, usize, usize) {
    let before = &*table;
    let (a,b) = std::thread::scope(|scope| {
        let first = scope.spawn(move || worker(before));
        let second = local(before);
        (first.join().unwrap(), second)
    });
    commit(table, a, b);
}
"""


def sources(here, work):
    work.mkdir(exist_ok=True, parents=True)
    for name, (bad, good, code) in CASES.items():
        text = (here / "mistakes" / (name + ".vva")).read_text()
        assert text.count(bad) == 1
        for valid, program in [(False, text), (True, text.replace(bad, good))]:
            leaf = work / (name + ("_ok" if valid else "_bad"))
            leaf.with_suffix(".vva").write_text(program)
            rust = program.replace("fn main() -> usize { example() }", 'fn main() { println!("{}", example()); }')
            if name == "shared":
                rust = rust.replace("std::task::update", "update") + RUST_UPDATE
            leaf.with_suffix(".rs").write_text(rust)
            yield name, valid, leaf, code


DIAGNOSTICS = {
    "entry": ("5:5", "E_BORROW counts conflicts with exclusive borrow", "5:5"),
    "double": ("9:26", "E_BORROW queue conflicts with exclusive borrow", "9:26"),
    "local": ("1:1", "E_BORROW local conflicts with shared borrow", "3:5"),
    "row": ("4:5", "E_BORROW rows[$] conflicts with shared borrow", "4:5"),
    "moved": ("5:5", "E_MOVE batch is uninitialized or moved", "5:5"),
    "shared": ("4:9", "E_BORROW assignment through an immutable place", "4:9"),
}


def verify(here, work, compiler, flags, engine):
    complete = 0
    for name, valid, leaf, code in sources(here, work / "controls"):
        site, reason, rust_site = DIAGNOSTICS[name]
        program = leaf.with_suffix(".vva")
        twin = leaf.with_suffix(".rs")
        commands = [
            ([compiler, "run", program, *flags, "--engine", engine], f"{program}:{site}: {reason}"),
            (["rustc", "--edition=2021", "--error-format=short", twin, "-o", leaf],
             f"{twin}:{rust_site}: error[{code}]"),
        ]
        for idx, (cmd, first) in enumerate(commands):
            result = subprocess.run(cmd, capture_output=True, timeout=60)
            if valid:
                result.check_returncode()
                if idx:
                    result = subprocess.run([leaf], check=True, capture_output=True, timeout=10)
                assert result.stdout == b"1\n", (name, cmd, result)
            else:
                assert result.returncode == 1 and not result.stdout, (name, cmd, result)
                assert result.stderr.decode().startswith(first), (first, result.stderr)
            complete += 1
    assert complete == 24
    print(f"controls complete {complete}/24: six precise refusals and six values per compiler")
