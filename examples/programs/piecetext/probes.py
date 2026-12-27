"""Compile direct spellings and their working counterparts under one root."""
from pathlib import Path
import shutil
from check import HERE, emit, invoke

FIXTURES = HERE / "probes"


def refuse(path, *parts):
    diagnostic = invoke("check", path, success=False)
    print(diagnostic.splitlines()[0], flush=True)
    assert all(part in diagnostic for part in parts), diagnostic


def slices(suite, tree):
    root = suite.root / "slices"
    root.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, root)
    path = root / "main.vva"
    body = (FIXTURES / "slices.vva").read_text()
    source = path.read_text().split("pub fn main")[0] + body
    path.write_text(source)
    invoke("run", emit(root), "--engine", suite.engine)
    loop = body[body.index("    let mut result"):body.index("\n}")]
    nested = """    plan.iter().map(|row| {
        row.iter().map(|s| store.lend(*s)).collect::<Vec<&[u8]>>()
    }).collect()"""
    path.write_text(source.replace(loop, nested))
    refuse(path, "E_BORROW", "returned view differs from its declared source")
    path.write_text(source.replace(".collect();", ".collect::<Vec<&'a [u8]>>();"))
    refuse(path, "E_UNSUPPORTED", "explicit named-region type arguments")
    path.write_text(source.replace("drop(plan);", "drop(plan); drop(store);"))
    refuse(path, "E_BORROW", "store")
