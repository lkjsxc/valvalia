"""Each negative test must fail at its own site. Execute both good twins."""
import subprocess


# name, valvalia first diagnostic, Rust location and code
TESTS = [
    ("local", "1:1: E_BORROW image conflicts with shared borrow", "3:5", "E0515"),
    ("overwrite", "4:5: E_BORROW rows[$] conflicts with shared borrow held by window", "4:5", "E0502"),
    ("alias", "8:19: E_BORROW sum conflicts with exclusive borrow", "8:19", "E0499"),
    ("temporary", "1:1: E_BORROW $vec conflicts with shared borrow", "2:5", "E0515"),
    ("moved", "6:9: E_MOVE strip is uninitialized or moved", "6:33", "E0382"),
    ("twice", "4:18: E_MOVE worker is uninitialized or moved", "6:22", "E0382"),
]


def refusal(argv, diagnostic):
    result = subprocess.run(argv, input=b"", capture_output=True, timeout=90)
    message = result.stderr.decode().splitlines()
    if result.returncode != 1 or result.stdout or not message or diagnostic not in message[0]:
        raise ValueError(f"expected {diagnostic}, exit {result.returncode}, {message[:3]}")


def check(run, root, work, compiler, flags, engine):
    folder = root / "fixtures" / "loans"
    binary = work / "positive"
    for name, reason, site, code in TESTS:
        ext = ".rs" if name in ("moved", "twice") else ".vva"
        rust = ["rustc", "--edition=2021", "--error-format=short", "-A", "warnings"]
        bad = folder / (name + ext)
        good = folder / (name + "_ok" + ext)
        refusal([*rust, bad, "--emit", "metadata", "-o", work / "reject.rmeta"],
                f"{bad.name}:{site}: error[{code}]")
        run([*rust, good, "-o", binary])
        if run([binary]):
            raise ValueError(f"unexpected Rust output from {name}")
        options = [*flags, "--engine", engine]
        bad = folder / (name + ".vva")
        good = folder / (name + "_ok.vva")
        refusal([compiler, "run", bad, *options], f"{bad.name}:{reason}")
        if run([compiler, "run", good, *options]):
            raise ValueError(f"unexpected valvalia output from {name}")
        print(f"{engine} {name} {reason}, Rust {site} {code}, twins passed", flush=True)
    if len(TESTS) != 6:
        raise ValueError("incomplete ownership census")
    print(f"{engine} ownership expected=12 completed=12 results=12 Rust parity complete", flush=True)
