"""Compile each ownership mistake and its nearest passing form on both compilers."""
from pathlib import Path
import subprocess


# Each pair changes only the lifetime or ownership edge under test.
PAIRS = {
    "reuse": (
        """fn main() {
    let mut buffer = vec![97u8];
    let request = &buffer[..];
    buffer.clear();
    assert_eq!(request.len(), 1);
}
""",
        "    buffer.clear();\n    assert_eq!(request.len(), 1);",
        "    assert_eq!(request.len(), 1);\n    buffer.clear();",
        "E0502",
    ),
    "local": (
        """fn reply<'a>(input: &'a str) -> &'a str {
    let local = String::from("temporary");
    local.as_str()
}
fn main() { assert_eq!(reply("ok"), "ok"); }
""",
        "local.as_str()", "input", "E0515",
    ),
    "capture": (
        """struct Handler<'a> { capture: &'a str }
fn main() {
    let saved;
    {
        let temporary = String::from("hello");
        saved = Handler { capture: temporary.as_str() };
    }
    assert_eq!(saved.capture.len(), 5);
}
""",
        '        let temporary = String::from("hello");',
        '        let temporary = "hello";',
        "E0597",
    ),
    "socket": (
        """fn transfer(socket: File) { drop(socket); }
fn dispatch(socket: File) {
    transfer(socket);
    drop(socket);
}
fn main() {}
""",
        "    drop(socket);", "", "E0382",
    ),
    "writer": (
        """fn main() {
    let mut response = Vec::new();
    let first = &mut response;
    let second = &mut response;
    first.push(1u8);
    second.push(2u8);
}
""",
        "    let second = &mut response;\n    first.push(1u8);",
        "    first.push(1u8);\n    let second = &mut response;",
        "E0499",
    ),
}


SITES = {
    "reuse": "4:5: E_BORROW buffer",
    "local": "1:1: E_BORROW local",
    "capture": "4:5: E_BORROW temporary",
    "socket": "4:10: E_MOVE socket",
    "writer": "4:18: E_BORROW response",
}


def check(compiler, root, tmp):
    for name, (bad, old, new, rust_code) in PAIRS.items():
        assert bad.count(old) == 1
        good = bad.replace(old, new)
        if name == "capture":
            good = good.replace("temporary.as_str()", "temporary")
        for suffix, source in (("pass", good), ("fail", bad)):
            path = Path(tmp) / f"{name}_{suffix}.vva"
            path.write_text(source)
            rust = path.with_suffix(".rs")
            rust.write_text(("use std::net::TcpStream as File;\n" if name == "socket" else "")+source)
            for tool, cmd in (
                ("rust", ["rustc", "--edition=2021", "-Aunused", "--emit=metadata",
                          "--out-dir", tmp, rust]),
                ("valvalia", [compiler, "check", path]),
            ):
                result = subprocess.run(cmd, capture_output=True, timeout=45, text=True, cwd=root)
                diag = result.stdout+result.stderr
                if suffix == "pass":
                    assert result.returncode == 0, (name, tool, diag)
                elif tool == "rust":
                    assert result.returncode != 0 and rust_code in diag, (name, diag)
                else:
                    assert result.returncode != 0, (name, "accepted mistake")
                    assert f"{path.name}:{SITES[name]}" in diag, (name, diag)
                    print(name, SITES[name], rust_code, "PASS twins", flush=True)
