"""Compare the compiler's convergence test with full snapshots after nested writes.

Run from the project root with python3 -I bench/compiler-refinement.py COMPILER.
The optional second argument is the path to the Rust witness compiler.
"""
from pathlib import Path
import subprocess
import sys
import tempfile


def between(source, first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]


def fragment():
    source = Path('src/elaborate/generic_check.vva').read_text()
    types = between(source, 'type ApplicationKey =', '#[derive(Default)]\npub(super) struct Contracts')
    methods = between(source, 'impl Contracts {', '    /// Only the generic verifier')
    return """mod probe {
    use std::collections::{BTreeMap, BTreeSet};
    mod a { pub type TypeId = usize; }
    type TraitIdentity = (usize, Vec<usize>);
""" + types + """
    #[derive(Default)]
    struct Contracts {
        equalities: BTreeMap<EqualityKey, usize>,
        applied_sources: BTreeMap<ApplicationKey, BTreeSet<TraitIdentity>>,
        refinements: Vec<Refinement>,
    }
""" + methods + """
    }

    // Two applications on one receiver, distinguished by captured substitutions.
    // Each has three equality operations and two sets of trait assumptions.
    fn write(c: &mut Contracts, op: usize) -> bool {
        let n = op / 5usize;
        let action = op % 5usize;
        let identity = (7usize, vec![n]);
        if action < 3usize {
            let key = (1usize, identity, "Item".to_string());
            c.set_equality(&key, if action == 0 { None } else { Some(action) });
            return true;
        }
        let key = (1usize, 2usize, vec![("T".to_string(), n)]);
        let mut seen = BTreeSet::new();
        seen.insert(identity);
        if action == 4 { seen.insert((8usize, vec![n])); }
        let previous = c.applied_sources.get(&key).cloned();
        c.set_application(key, seen) == previous
    }

    fn pass(c: &mut Contracts, operations: usize, outer: bool) -> bool {
        let applications = c.applied_sources.clone();
        let equalities = c.equalities.clone();
        c.refinements.push(Refinement::default());
        if !write(c, operations % 10usize) { return false; }
        let mut remaining = operations / 10usize;
        if outer {
            if !pass(c, remaining, false) { return false; }
            remaining /= 100usize;
        }
        if !write(c, remaining % 10usize) { return false; }
        let before = c.refinements.pop().unwrap();
        c.unchanged(&before) == (c.applied_sources == applications && c.equalities == equalities)
    }

    pub fn exercise() -> usize {
        for sequence in 0usize..10000usize {
            let mut c = Contracts::default();
            if !write(&mut c, 1) || !write(&mut c, 3) { return 0; }
            if !pass(&mut c, sequence, true) || !c.refinements.is_empty() { return 0; }
        }
        20000
    }
}
"""


def run(compiler, rustc=None):
    program = fragment()
    with tempfile.TemporaryDirectory(dir='target') as temp:
        source = Path(temp) / 'main.vva'
        source.write_text(program + 'fn main() -> usize { probe::exercise() }\n')
        out = subprocess.check_output([compiler, 'run', str(source), '--engine', 'native',
                                       '--no-store', '--library-dir', 'library'])
        if out.strip() != b'20000':
            raise ValueError(out)
        print('valvalia matched all 20000 pass boundaries')
        if rustc:
            source.write_text(program + 'fn main() { assert_eq!(probe::exercise(), 20000); }\n')
            exe = Path(temp) / 'compare'
            subprocess.run([rustc, '--edition=2024', str(source), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
            print('Rust matched all 20000 pass boundaries')


if __name__ == '__main__':
    run(*sys.argv[1:])
