"""Drive the actual command, plus a Rust compilation of the shared model."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CASES = []


def case(query, expected):
    CASES.append((query, expected))


def operands():
    for bits, names in [
        (8, "al cl dl bl spl bpl sil dil r8b r9b r10b r11b r12b r13b r14b r15b"),
        (16, "ax cx dx bx sp bp si di r8w r9w r10w r11w r12w r13w r14w r15w"),
        (32, "eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d"),
        (64, "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15"),
    ]:
        for i, name in enumerate(names.split()):
            case("operand " + name, f"reg {bits} {i}")
    for text, expected in {
        "-12": "imm -12", "0xabc": "imm 2748", "finish": "label finish",
        "[rax]": "mem 0 0 16 1 0 ", "[r12 + r13*4 - 19]": "mem 0 12 13 4 -19 ",
        "[r8*8+127]": "mem 0 16 8 8 127 ", "[rip+msg]": "mem 0 17 16 1 0 msg",
        "qword [rip-8]": "mem 64 17 16 1 -8 ", "[99]": "mem 0 16 16 1 99 ",
        "[]": "error 2 address", "[rax": "error 5 syntax", "[eax]": "error 2 address",
        "12z": "error 3 syntax", "[rax+rsp*2]": "error 6 address",
        "[rax+rcx*3]": "error 10 scale", "[rip+r9]": "error 6 address",
        "[r9-rax]": "error 5 address", "[rcx+]": "error 6 address",
    }.items():
        case("operand " + text, expected)


def rust_model(tmp):
    source = (HERE / "main.vva").read_text().split("pub fn main(")[0]
    for path in HERE.glob("*.vva"):
        if path.stem != "main":
            (tmp / (path.stem + ".rs")).write_text(path.read_text())
    (tmp / "main.rs").write_text(source + """
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    print!("{}", batch(&text));
}
""")
    exe = tmp / "model"
    subprocess.run(["rustc", "--edition=2021", "-Adead_code", "-O", tmp / "main.rs",
                    "-o", exe], check=True, timeout=40)
    return [exe]


def compare(command, name):
    data = "".join(q + "\n" for q, _ in CASES)
    start = time.monotonic()
    result = subprocess.run(command, input=data, text=True, stdout=subprocess.PIPE,
                            check=True, cwd=ROOT, timeout=600)
    rows = result.stdout.splitlines()
    for i, (query, want) in enumerate(CASES):
        got = rows[i] if i < len(rows) else None
        if got != want:
            raise AssertionError((name, i, query[:100], want[:160], str(got)[:160]))
    assert len(rows) == len(CASES)
    print(f"{name} matched {len(rows)} in {time.monotonic()-start:.3f}s", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, choices=range(1, 2), default=1)
    args = parser.parse_args()
    operands()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as directory:
        compare(rust_model(Path(directory)), "rust")
        compare([os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva", "--no-store",
                 "--engine", args.engine, "--grant", "input", "--grant", "out"], args.engine)
    print(f"complete through {args.through}, {len(CASES)}/{len(CASES)} cases")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"failed with {len(CASES)} cases requested: {error}")
        raise
