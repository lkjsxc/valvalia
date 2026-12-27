"""Run direct source probes in isolation and compare the usable forms."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from history_check import RUNS
from season_check import SOURCE, compare
from transfer_check import image


def refuse(compiler, entry, timeout, *reasons):
    proc = subprocess.run([compiler, "check", entry], capture_output=True, text=True,
                          timeout=timeout)
    assert proc.returncode == 1 and all(r in proc.stderr for r in reasons), proc
    print(proc.stderr.splitlines()[0])


def execute(compiler, ir, engine, timeout, data):
    return subprocess.run([compiler, "run", ir, "--engine", engine, "--grant", "input",
                           "--grant", "out"], timeout=timeout, input=data, text=True,
                          check=True, capture_output=True).stdout.splitlines()


def archive(root, invoke):
    (root / "pack").write_text(SOURCE)
    file = root / "campaign"
    file.write_text(image([RUNS[0], RUNS[1], RUNS[0]], [(7, 1), (7, 2), (8, 1)]))
    compare(invoke(root, ["recover"]), ["generation 3"])
    return file.read_text()


def views(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        data = archive(root, invoke)
        main = root / "main.vva"
        shutil.copy(here / "fixtures/trial.vva", main)
        path = root / "pick.vva"
        text = (here / "fixtures/pick.vva").read_text()
        path.write_text(text)
        compare(execute(compiler, emit(root), engine, timeout, data),
                ["5226", "1000", "5226", "0000", "5226", "0000"])
        path.write_text(text.replace("]).collect();", "]).collect::<Vec<&'a [u8]>>();"))
        refuse(compiler, main, timeout, "E_UNSUPPORTED", "explicit named-region")
        path.write_text(text[:text.index("    let mut result")] + """
    plan.iter().map(|row| {
        row.iter().map(|p| &data[p.0..p.1]).collect::<Vec<&[u8]>>()
    }).collect()
}
""")
        refuse(compiler, main, timeout, "E_BORROW", "returned view differs")
        path.write_text(text)
        main.write_text(main.read_text().replace("drop(plan);", "drop(plan); drop(bytes);"))
        refuse(compiler, main, timeout, "bytes conflicts with shared borrow")


def windows(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        data = archive(root, invoke)
        for name in ("pick", "window"):
            shutil.copy(here / f"fixtures/{name}.vva", root)
        main = root / "main.vva"
        text = (here / "fixtures/reader.vva").read_text()
        main.write_text(text)
        ir = emit(root)
        compare(execute(compiler, ir, engine, timeout, data),
                ["5226", "1000", "5226", "0000", "5226", "0000"])
        compare(execute(compiler, ir, engine, timeout, ""), [])
        main.write_text(text.replace("let view = match Window::open(data)",
                                     "let open = Window::open; let view = match open(data)"))
        refuse(compiler, main, timeout, "E_SEAL", "in $closure")
        main.write_text(text.replace("match Window::open(data) { Ok(v) => v, Err(_) => return None }",
                                     "Window::open(data).ok()?"))
        refuse(compiler, main, timeout, "E_SEAL", "prelude::ok")
        main.write_text(text.replace("Some(view.track())", "Some(view.bytes)"))
        refuse(compiler, main, timeout, "E_SEAL", "Window")
        main.write_text(text.replace(
            "fn read(data: &[u8]) -> Option<&[u8]> {",
            """struct Picker<'a> { take: Box<dyn Fn(&'a [u8]) -> Result<Window<'a>, ()>> }
fn read<'a>(data: &'a [u8]) -> Option<&'a [u8]> {
    let picker = Picker { take: Box::new(|d| Window::open(d)) };""").replace(
            "match Window::open(data)", "match (picker.take)(data)"))
        refuse(compiler, main, timeout, "E_UNSUPPORTED", "dyn closures returning views")


def branch_loans(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        data = archive(root, invoke)
        main = root / "main.vva"
        text = (here / "fixtures/exit.vva").read_text()
        ret = "return row[4].as_bytes()[0] as usize;"
        for form in [text, text.replace(ret, "if seen <= 32 { " + ret + " }"),
                     text.replace("let text =", "{ let text =", 1).replace("buf.clear();", "} buf.clear();")]:
            main.write_text(form)
            compare(execute(compiler, emit(root), engine, timeout, data), ["49", "48", "0"])
        main.write_text(text.replace(ret, "buf.clear(); " + ret))
        refuse(compiler, main, timeout, "E_BORROW", "conflicts")
