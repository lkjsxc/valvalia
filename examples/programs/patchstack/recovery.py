"""Process interruption at publication boundaries, in a private instrumented copy."""
import fcntl
from pathlib import Path
import shutil
import subprocess
import time

BARRIERS = {
    "created": 'let mut file = root.create_private("next")?;',
    "written": 'file.write_all(image)?;',
    "synced": 'file.sync()?;',
    "renamed": 'root.rename("next", "history")?;',
    "durable": '// Directory sync completed.',
    "reply": '// Reply ready.',
}


def instrument(here, clone, emit):
    clone.mkdir()
    for path in here.glob("*.vva"):
        shutil.copy(path, clone)
    module = clone / "publication.vva"
    text = module.read_text()
    for name, anchor in BARRIERS.items():
        assert text.count(anchor) == 1, anchor
        text = text.replace(anchor, anchor + f'\n        barrier(root, "{name}");')
    text = text.replace("if let Err(e) = root.sync()", "if let Err(e) = directory_sync(root)")
    module.write_text(text + """
pub fn barrier(root: &mut Directory, name: &str) {
    if let Ok(mut gate) = root.open_regular(name) {
        let marker = root.create_private("ready").unwrap();
        drop(marker);
        gate.lock_wait().unwrap();
    }
}

pub fn directory_sync(root: &mut Directory) -> Result<(), i64> {
    if root.open_regular("failure").is_ok() { return Err(5); }
    root.sync()
}
""")
    local = clone / "local.vva"
    anchor = "root.rename(&temp, name)?;"
    assert local.read_text().count(anchor) == 1
    local.write_text(local.read_text().replace(anchor,
                     'crate::publication::barrier(root, "local-cut");\n    ' + anchor))
    content = clone / "content.vva"
    text = content.read_text()
    for name, anchor in [("gc-cut", "removed += 1;"), ("blob-written", "file.write_all(body.data.as_slice())?;"),
                         ("blob-renamed", 'root.rename_new("object-next", &body.name)?;')]:
        assert text.count(anchor) == 1
        text = text.replace(anchor, anchor + f'\n                crate::publication::barrier(root, "{name}");')
    content.write_text(text.replace("if let Err(e) = root.sync()",
                                    "if let Err(e) = crate::publication::directory_sync(root)"))
    return emit(clone)


def interrupt(test, name, request):
    ready = test.store / "ready"
    path = test.store / name
    with path.open("xb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        with subprocess.Popen(test.command(), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, start_new_session=True) as proc:
            try:
                proc.stdin.write(request)
                proc.stdin.close()
                deadline = time.monotonic() + 120
                while not ready.exists():
                    assert proc.poll() is None and time.monotonic() < deadline, name
                    time.sleep(0.02)
            finally:
                if proc.poll() is None:
                    import os
                    import signal
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=10)
            assert proc.returncode == -9 and proc.stdout.read() == b""
    ready.unlink()
    path.unlink()
