"""Require all six independent diagnostics and execute their corrected twins."""
import re
import subprocess

# The checker reports all failed function bodies. Match the line of every
# individual change. Missing even one diagnostic fails the comparison.
CASES = [
    (3, "external", "&local", 1, "E_BORROW", "E0515"),
    (8, "q[0]", "upload", 8, "E_MOVE", "E0382"),
    (13, "let _copy = tile[0]", "tile[0] = 7", 13, "E_BORROW", "E0502"),
    (17, "; 2", "; 8", 17, "E_TYPE", "E0308"),
    (20, "move || 5usize", "move || batch[0]", 20, "E_MOVE", "E0382"),
    (25, "+ local", "+ worker.join()", 25, "E_MOVE", "E0382"),
]


def mutate(source, changes):
    lines = source.splitlines()
    for n, old, new, *_ in changes:
        assert lines[n-1].count(old)==1
        lines[n-1] = lines[n-1].replace(old,new)
    return "\n".join(lines)+"\n"


def rust(source):
    lines = source.splitlines()
    for start in (20,24):
        first,second = lines[start-1].split("::spawn(")[1][:-2].split(", ")
        lines[start-1] = ("    std::thread::scope(|scope| { let worker = scope.spawn("
                          + first+"); let local = ("+second+")();")
        lines[start] = lines[start].replace("worker.join()", "worker.join().unwrap()")+" })"
    lines[-2] = '    println!("{}", '+lines[-2].strip()+");"
    lines[-4] = "fn main() {"
    return "\n".join(lines)+"\n"


def refuse(argv):
    proc = subprocess.run(argv,capture_output=True,timeout=60)
    assert proc.returncode==1 and not proc.stdout,(proc.returncode,proc.stdout,proc.stderr)
    return proc.stderr.decode()


def check(lib,engine,tmp):
    good = lib.HERE/"cases/ownership.vva"
    text = good.read_text()
    bad = tmp/"wrong.vva"
    bad.write_text(mutate(text,CASES))
    def invoke(path):
        return [lib.COMPILER,"run",path,*lib.FLAGS,"--engine",engine]
    assert lib.run(invoke(good))==b"32\n"
    diagnostic = refuse(invoke(bad))
    src = tmp/"control.rs"
    binary = tmp/"control"
    cmd = ["rustc","--edition=2021","-Awarnings",src,"-o",binary]
    src.write_text(rust(text))
    lib.run(cmd)
    assert lib.run([binary])==b"32\n"
    for case in CASES:
        line,_,_,site,code,error = case
        assert re.search(rf"wrong.vva:{site}:\d+: {code} ",diagnostic),diagnostic
        src.write_text(rust(mutate(text,[case])))
        message = refuse(cmd)
        assert f"error[{error}]" in message and f"control.rs:{line}:" in message,message
        print(f"change={line} site={site} {engine}={code} rust={error}")
    print("paired compiler checks expected=6 completed=6 missing=0 twins=32")
