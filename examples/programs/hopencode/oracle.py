"""Independent source-level CPU for the test programs. Labels index statements."""
REGS = {}
for width, names in [
    (64, "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15"),
    (32, "eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d"),
    (8, "al cl dl bl spl bpl sil dil r8b r9b r10b r11b r12b r13b r14b r15b"),
]:
    for i, name in enumerate(names.split()):
        REGS[name] = i, width


def signed(n, width):
    half = 1 << (width - 1)
    return (n + half) % (2 * half) - half


def simulate(source):
    labels, code = {}, []
    for line in source.split("|"):
        if line.endswith(":"):
            labels[line[:-1]] = len(code)
        else:
            op, _, tail = line.partition(" ")
            code.append((op, tail.split(", ")))
    registers = [0] * 16
    registers[4] = 65536
    memory = bytearray(65536)
    pc = count = taken = 0
    sf = zf = pf = cf = of = False

    def condition(cc):
        return dict(o=of, no=not of, b=cf, ae=not cf, e=zf, ne=not zf,
                    be=cf or zf, a=not (cf or zf), s=sf, ns=not sf,
                    p=pf, np=not pf, l=sf != of, ge=sf == of,
                    le=zf or sf != of, g=not zf and sf == of)[cc]

    def address(arg):
        expr = arg.split("[")[1][:-1].replace("-", "+-")
        total = 0
        for term in expr.split("+"):
            base, _, factor = term.partition("*")
            total += read(base) * int(factor or 1)
        return total

    def read(arg):
        if arg in REGS:
            index, width = REGS[arg]
            return registers[index] % (1 << width)
        if "[" in arg:
            pos = address(arg)
            return int.from_bytes(memory[pos:pos + size], "little")
        return int(arg, 0)

    def write(arg, n):
        if "[" in arg:
            offset = address(arg)
            memory[offset:offset + size] = (n % (1 << bits)).to_bytes(size, "little")
        else:
            index, width = REGS[arg]
            high = registers[index] & ~255 if width == 8 else 0
            registers[index] = high + n % (1 << width)

    def push(n):
        registers[4] -= 8
        memory[registers[4]:registers[4]+8] = (n % (1 << 64)).to_bytes(8, "little")

    def pop():
        registers[4] += 8
        return int.from_bytes(memory[registers[4]-8:registers[4]], "little")

    while count < 50000000:
        op, args = code[pc]
        pc += 1
        count += 1
        a = args[0]
        b = args[1] if len(args) > 1 else ""
        bits = REGS.get(a, REGS.get(b, (0, 64)))[1]
        size = bits // 8
        if op == "ret":
            if registers[4] == 65536:
                break
            pc = pop()
            taken += 1
        elif op == "call":
            push(pc)
            pc = labels[a]
            taken += 1
        elif op.startswith("j"):
            if op == "jmp" or condition(op[1:]):
                pc = labels[a]
                taken += 1
        elif op.startswith("set"):
            write(a, int(condition(op[3:])))
        elif op == "push":
            push(read(a))
        elif op == "pop":
            write(a, pop())
        elif op == "mov":
            write(a, read(b))
        elif op == "lea":
            write(a, address(b))
        else:
            x, y = (read(v) % (1 << bits) for v in args[-2:])
            sx, sy = signed(x, bits), signed(y, bits)
            if op == "imul":
                product = sx * sy
                cf = of = product != signed(product, bits)
                sf = pf = zf = False
                write(a, product)
                continue
            if op in ("shl", "shr", "sar"):
                y %= bits
                if not y:
                    continue
                if op == "shl":
                    z = x << y
                    cf = bool(z >> bits & 1)
                    of = y == 1 and cf != (signed(z, bits) < 0)
                else:
                    z = (x if op == "shr" else sx) >> y
                    cf = bool(x >> (y - 1) & 1)
                    of = y == 1 and sx < 0 and op == "shr"
            elif op in ("add", "sub", "cmp"):
                z = x + y if op == "add" else x - y
                cf = z < 0 or z >= 1 << bits
                of = signed(z, bits) != (sx + sy if op == "add" else sx - sy)
            else:
                z = {"test": x & y, "and": x & y, "or": x | y, "xor": x ^ y}[op]
                cf = of = False
            z %= 1 << bits
            zf, sf, pf = z == 0, signed(z, bits) < 0, (z & 255).bit_count() % 2 == 0
            if op not in ("cmp", "test"):
                write(a, z)
    else:
        raise ValueError("step limit")
    flags = cf + 4 * pf + 64 * zf + 128 * sf + 2048 * of
    return " ".join(map(str, [count, taken, flags] + registers))


PROGRAMS = [
    "mov eax, 2147483647|add eax, 1|seto bl|ret",
    "mov rax, -1|add rax, 1|setb dl|ret",
    "mov eax, 0|sub eax, 1|setl cl|ret",
    "mov r9, -5|imul r9, r9, -7|ret",
    "mov eax, 2147483647|imul eax, eax|ret",
    "mov rdi, 99|push rdi|pop r12|ret",
    "push -1|pop rbx|ret",
    "mov r8, 30|call plus|ret|plus:|add r8, 12|ret",
    "mov rax, 1000|mov rcx, 3|lea r9, [rax+rcx*4-8]|ret",
    "mov rsi, 2048|mov rax, 123|mov [rsi], rax|mov r10, [rsi]|ret",
    "mov rax, 12|and rax, 10|or rax, 1|xor rax, 3|ret",
    "mov rax, 5|test rax, 2|sete dl|setne bl|ret",
    "mov rdx, 7|cmp rdx, 9|jae bad|mov eax, 3|bad:|ret",
    "mov rcx, 4|mov rdx, 9|shl rdx, cl|ret",
    "mov eax, -1|shr eax, 1|ret",
    "mov r8, -16|sar r8, 3|ret",
    "mov rax, -1|mov eax, 8|cmp eax, 8|setne al|ret",
    "mov r9, 7|loop:|add eax, 2|sub r9, 1|jne loop|ret",
    "mov eax, 0|jmp last|mov eax, 11|last:|ret",
    "mov ecx, 499999|again:|sub ecx, 1|jne again|ret",
]
