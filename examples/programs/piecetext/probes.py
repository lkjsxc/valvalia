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


def results(suite, tree):
    root = suite.root / "results"
    root.mkdir()
    shutil.copy(FIXTURES / "selected.vva", root)
    path = root / "main.vva"
    source = (FIXTURES / "results.vva").read_text()
    path.write_text(source)
    invoke("run", emit(root), "--engine", suite.engine)
    path.write_text(source.replace("let callable = |n: usize| pick(n);",
        "let callable: Box<dyn Fn(usize) -> Result<&'static [u8], usize>> = "
        "Box::new(|n: usize| pick(n));"))
    refuse(path, "E_UNSUPPORTED", "static lifetime constraint has no supported stored reference")
    path.write_text(source.replace("match Selected::choose(data, end) { Ok(v) => v, Err(_) => return None }",
                                   "Selected::choose(data, end).ok()?"))
    refuse(path, "E_SEAL", "prelude::ok", "Selected")
    for misuse in ("let row = Selected { bytes: data };", "let _bad = item.bytes;"):
        path.write_text(source.replace("Some(item.read()", misuse + "\n    Some(item.read()"))
        refuse(path, "E_SEAL", "declared member of selected::Selected")


def exits(suite, tree):
    root = suite.root / "rows"
    root.mkdir()
    path = root / "main.vva"
    source = (FIXTURES / "exits.vva").read_text()
    conditional = source.replace("    return;\n", "    if old == *doc { return; }\n")
    scoped = source.replace("                let text =", "                {\n                let text =")
    scoped = scoped.replace("                source.pending.clear();", "                }\n                source.pending.clear();")
    scoped = scoped.replace("                    if old != *doc { out.write(answer.as_bytes()); }\n", "")
    for label, code in [("direct", source), ("conditional", conditional), ("scoped", scoped)]:
        path.write_text(code)
        assert invoke("run", emit(root), "--engine", suite.engine, "--grant", "out") == "t"
        print(suite.engine, "row exit", label, "t")
    path.write_text(conditional.replace("let old = *doc;", "source.pending.clear(); let old = *doc;"))
    refuse(path, "17:21: E_BORROW", "shared borrow held by row")
