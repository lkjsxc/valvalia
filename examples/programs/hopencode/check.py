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


def addresses():
    bases = "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split()
    # Handwritten ModRM/SIB suffixes for mod=00, reg=0 and no index.
    plain = ["00", "01", "02", "03", "0424", "4500", "06", "07"]
    for i, base in enumerate(bases):
        prefix = "48" if i < 8 else "49"
        low = i % 8
        case(f"address [{base}]", prefix + plain[low])
        for d in [-129, -128, -1, 1, 127, 128]:
            size = 1 if -128 <= d <= 127 else 4
            mod = 64 if size == 1 else 128
            data = bytes([mod + low]) + (b"\x24" if low == 4 else b"")
            case(f"address [{base}{d:+}]", prefix + (data + d.to_bytes(size, "little", signed=True)).hex())
    for expr, expected in {
        "[rip+18]": "480512000000", "[r12+r13*4]": "4b04ac",
        "[rbp+rcx*2]": "48444d00", "[r13+r12*8-1]": "4b44e5ff",
        "[r8*2]": "4a044500000000", "[8]": "48042508000000",
        "[rsp+rdx]": "480414", "[rcx+r12*4+128]": "4a84a180000000",
    }.items():
        case("address " + expr, expected)


# Each tuple is a separately specified encoding. No product table is imported.
def instructions():
    for wide, dest, src, rex in [(True, "r9", "r10", "4d"), (False, "r9d", "r10d", "45")]:
        for op, store, ext in [
            ("add", "01", 0), ("sub", "29", 5), ("and", "21", 4),
            ("or", "09", 1), ("xor", "31", 6), ("cmp", "39", 7),
        ]:
            yield f"{op} {dest}, {src}", rex + store + "d1"
            for n in [-2147483648, -65536, -129, -128, -127, -17, -1, 0, 1, 2, 3,
                      7, 15, 16, 32, 64, 126, 127, 128, 255, 256, 32767, 65536, 2147483647]:
                size = 1 if -128 <= n <= 127 else 4
                prefix = "49" if wide else "41"
                opcode = "83" if size == 1 else "81"
                field = f"{193 + ext * 8:02x}"
                yield f"{op} {dest}, {n}", prefix + opcode + field + n.to_bytes(size, "little", signed=True).hex()
    yield from {
        "mov rax, rbx": "4889d8", "mov edi, 127": "bf7f000000",
        "mov r9, -7": "49c7c1f9ffffff", "mov rax, 4294967296": "48b80000000001000000",
        "mov rdx, [r12]": "498b1424", "mov [rbp], ecx": "894d00",
        "lea rax, [r9+r10*8-1]": "4b8d44d1ff", "add eax, 128": "0580000000",
        "test rax, 1": "48a901000000", "test rdx, rcx": "4885ca",
        "imul rax, rdi": "480fafc7", "imul eax, ebx, 9": "6bc309",
        "imul rax, [rsi], 1000": "486906e8030000", "shl rax, 1": "48d1e0",
        "shr edx, cl": "d3ea", "sar r8, 3": "49c1f803", "push r12": "4154",
        "pop r15": "415f", "push -1": "6aff", "push 128": "6880000000",
        "ret": "c3", "call rax": "ffd0", "jmp 8": "eb08", "jne -2": "75fe",
        "je 128": "0f8480000000", "setge dil": "400f9dc7", "seto r12b": "410f90c4",
    }.items()


def fixture(name):
    return "|".join((HERE / "fixtures" / name).read_text().splitlines())


def labels():
    case("asm again:|sub eax, 1|jne again|ret", "1 83e80175fbc3")
    case("asm call done|ret|done:|ret", "1 e801000000c3c3")
    case("asm jmp exit|" + "ret|" * 127 + "exit:", "1 eb7f" + "c3" * 127)
    case("asm start:|" + "ret|" * 127 + "jg start", "2 " + "c3" * 127 + "0f8f7bffffff")
    # At run, the initial displacement is +127. The following jump grows
    # by three, forcing a second promotion. A stale rel8 would land at wrong.
    case("asm " + fixture("cascade.asm"),
         "3 eb7cb801000000c3" + "c3" * 118 + "e982000000e983000000" +
         "c3" * 125 + "b802000000c3c3")


def diagnostics():
    for text, location, reason in [
        ("mov rax, ecx", "2:10", "width"),
        ("sub eax, 4294967296", "2:10", "range"),
        ("jmp missing", "2:5", "unknown label"),
        ("lea rax, [rip+absent]", "2:10", "unknown label"),
        ("mov eax, [r8+rsp*4]", "2:14", "address"),
        ("mov eax, [r8+r9*3]", "2:17", "scale"),
        ("mov [rdi], 9", "2:5", "width"),
        ("mov ax, bx", "2:5", "width"),
        ("here:", "2:1", "duplicate"),
        ("shl eax, 256", "2:10", "range"),
        (".byte 256", "2:7", "range"),
        ("go home", "2:1", "opcode"),
        ("mov rax, 18446744073709551616", "2:10", "range"),
    ]:
        case("asm here:|" + text, f"error {location} {reason} | {text}")


def execution():
    from oracle import PROGRAMS, simulate
    for source in PROGRAMS + [fixture("cascade.asm")]:
        case("run " + source, simulate(source))
    case("emulate b82a000000c3", simulate("mov eax, 42|ret"))
    case("run mov rax, [rip+v]|ret|v:|.quad 0x1234", simulate("mov rax, 4660|ret"))
    case("run pop rax|ret", "error 1 stack")
    case("run mov eax, [65535]|ret", "error 7 memory")


def layout():
    body = ("entry:|mov eax, 1|cmp eax, 1|je yes|jmp no|"
            "no:|mov ebx, 4|jmp end|yes:|mov ebx, 5|jmp end|end:|ret")
    case("layout entry>yes=99,entry>no=1;" + body, "entry,yes,end,no 4 2")
    case("layout entry>yes=1,entry>no=99;" + body, "entry,no,end,yes 4 0")
    case("layout entry>yes=1,entry>no=99;" + body.replace("mov eax, 1", "mov eax, 0"),
         "entry,no,end,yes 4 2")
    case("layout entry>no=9;entry:|ret", "error 1 edge")
    case("layout ;a:|jmp b|b:|ret", "a,b 2 1")


def sections():
    for left, right, expected in [
        ("top:|jmp next", "next:|jne top|ret", "1 eb0075fcc3"),
        ("mov eax, [rip+value]|ret", "value:|.long 77", "1 8b0501000000c34d000000"),
        ("f:|ret", "call f|ret", "1 c3e8faffffffc3"),
        ("jmp end|" + "ret|" * 127 + "ret", "end:|ret", "2 e980000000" + "c3" * 129),
    ]:
        case("asm " + left + "|" + right, expected)
        for mode in ("parallel", "reverse"):
            case(mode + " " + left + ";" + right, expected)
    for code, cc in enumerate("o no b ae e ne be a s ns p np l ge le g".split()):
        for asm, data in [
            (f"j{cc} 1", f"{112+code:02x}01"),
            (f"j{cc} 130", f"0f{128+code:02x}82000000"),
            (f"set{cc} al", f"0f{144+code:02x}c0"),
        ]:
            case("encode " + asm, data)
            case("decode " + data, asm)
    case("parallel L:|ret;L:|ret", "error 1 duplicate")
    case("reverse L:|ret;L:|ret", "error 1 duplicate")


def rust_model(tmp):
    source = (HERE / "main.vva").read_text().split("pub fn main(")[0]
    for path in HERE.glob("*.vva"):
        if path.stem != "main":
            body = path.read_text()
            if path.stem == "sections":
                paired = "par { parse(rows, first), parse(rows, second) }"
                assert body.count(paired) == 1
                body = body.replace(paired, """std::thread::scope(|scope| {
        let worker = scope.spawn(|| parse(rows, second));
        (parse(rows, first), worker.join().unwrap())
    })""")
            (tmp / (path.stem + ".rs")).write_text(body)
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
    parser.add_argument("--through", type=int, choices=range(1, 14), default=13)
    args = parser.parse_args()
    operands()
    if args.through >= 2: addresses()
    if args.through >= 3:
        for asm, data in instructions(): case("encode " + asm, data)
    if args.through >= 4:
        for asm, data in instructions(): case("decode " + data, asm)
        case("decode 488b", "error 3 truncated")
        case("decode 488dc1", "error 3 address")
        case("decode 0", "error 1 hex")
    if args.through >= 5: labels()
    if args.through >= 6:
        case("asm mov rax, [rip+v]|ret|v:|.quad 0x1234", "1 488b0501000000c33412000000000000")
        case("asm v:|.byte 1, 2, 255|lea r10, [rip+v+1]", "1 0102ff4c8d15f7ffffff")
        case("asm mov dword [rip+dest], 42|dest:|.long -1", "1 c705000000002a000000ffffffff")
    if args.through >= 7: diagnostics()
    if args.through >= 8: execution()
    if args.through >= 9:
        corpus = list(instructions())
        sample = [corpus[(i * 113 + 37) % len(corpus)] for i in range(5000)]
        case("roundtrip " + "|".join(x for x, _ in sample), "".join(y for _, y in sample))
    if args.through >= 10: layout()
    if args.through >= 11:
        case("asm L0:|ret|L1:|ret|L2:|push rax|ret", "1 c3c350c3")
        case("asm L0:|ret|L1:|ret|L0:|ret", "error 5:1 duplicate | L0:")
        case("asm L0:|push 1|L1:|push 11|L2:|push 111", "1 6a016a0b6a6f")
    if args.through >= 13: sections()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as directory:
        if args.through >= 12:
            import mistakes
            mistakes.check(Path(directory))
        model = rust_model(Path(directory))
        engine = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva", "--no-store",
                  "--engine", args.engine, "--grant", "input", "--grant", "out"]
        if args.through >= 13:
            engine += ["--grant", "threads=2"]
            if args.engine == "native":
                import threads
                threads.observe(engine[0], HERE / "main.vva", Path(directory))
        if args.through >= 11:
            import benchmark
            benchmark.speed(model, engine, args.engine, ROOT)
        compare(model, "rust")
        compare(engine, args.engine)
    print(f"complete through {args.through}, {len(CASES)}/{len(CASES)} cases")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"failed with {len(CASES)} cases requested: {error}")
        raise
