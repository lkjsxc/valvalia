"""One local edit per passing twin. Require a diagnostic at the intended site."""
from pathlib import Path
import subprocess

SAMPLES = Path(__file__).with_name("ownership")
MISTAKES = {
    "twice": ("n == 9", "buyer.settle() == n", "E0382"),
    "early": ("return seller.settle() == 9;", "return true;", None),
    "unpack": ("(a,b) == (8,3)", "pair.unpack() == (a,b)", "E0382"),
    "forge": ("source::Pair::issue()", "source::Pair { buyer: 8, seller: 3 }", None),
    "head": ("let value = *first;\n    queue.push(3);", "queue.push(3);\n    let value = *first;", "E0502"),
    "jobs": ("read(other)", "read(book)", "E0382"),
}


def amend(text, key):
    a, b, _ = MISTAKES[key]
    assert text.count(a) == 1
    return text.replace(a,b)


def rust_case(key, src):
    if key == "jobs":
        return (SAMPLES / "jobs.rs").read_text()
    plain = src.replace("linear struct", "struct").replace("sealed struct", "struct")
    return plain.replace("pub fn main()", "fn answer()") + "\nfn main() { assert!(answer()); }\n"


def attempt(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=30)


DIAGNOSTICS = {
    "twice": "9:5: E_MOVE buyer is uninitialized or moved",
    "early": "7:15: E_OBLIGATION cannot drop seller",
    "unpack": "9:5: E_MOVE pair is uninitialized or moved",
    "forge": "9:16: E_SEAL only the defining unit",
    "head": "4:5: E_BORROW queue conflicts with shared borrow held by first",
    "jobs": "5:64: E_MOVE book is uninitialized or moved",
    "forward": "7:44: E_OBLIGATION opaque ?Drop owners cannot cross a call",
    "swap": "6:5: E_OBLIGATION intrinsics cannot transfer or discharge an obligation",
}


def rust_check(work, key, src, expected):
    source = work / (key + ".rs")
    binary = work / ("test-" + key)
    source.write_text(src)
    r = attempt(["rustc", "--edition=2021", source, "-o", binary])
    if expected:
        assert r.returncode == 1 and f"error[{expected}]" in r.stderr, r.stderr
    else:
        assert r.returncode == 0, r.stderr
        assert attempt([binary]).returncode == 0


def ownership(compiler, flags, engine, work):
    for key, diagnosis in DIAGNOSTICS.items():
        file = work / (key + ".vva")
        argv = [compiler, "run", file, *flags, "--engine", engine]
        if key == "jobs":
            argv.extend(["--grant", "threads=2"])
        source = (SAMPLES / (key + ".vva")).read_text()
        if key in MISTAKES:
            good, bad = source, amend(source, key)
            twin = rust_case(key, source)
            rust_check(work, key, twin, None)
            rust_check(work, key, amend(twin, key), MISTAKES[key][2])
            if key == "forge":
                # Rust has field privacy. With public fields it has no sealed representation.
                private = twin.replace("pub buyer:", "buyer:").replace("pub seller:", "seller:")
                rust_check(work, key, private, None)
                rust_check(work, key, amend(private, key), "E0451")
        else:
            good, bad = (SAMPLES / (key + "_ok.vva")).read_text(), source
        file.write_text(good)
        ok = attempt(argv)
        assert ok.returncode == 0 and ok.stdout == "true\n", (key, ok.stderr)
        file.write_text(bad)
        refused = attempt(argv)
        assert refused.returncode == 1 and not refused.stdout, (key, refused)
        assert f"{file}:{diagnosis}" in refused.stderr, (key, refused.stderr)
        print(key, diagnosis)
    print("complete 6 ownership edits, 2 language limits, 8 passing twins and Rust controls")
