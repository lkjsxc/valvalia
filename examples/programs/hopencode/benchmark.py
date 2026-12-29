"""Wall times include the command startup and all text I/O. No host byte execution."""
import subprocess
import time

BLOCK = "push rax|pop rdx|add eax, 1|xor ecx, ecx|push rcx|pop rdx|sub eax, 1|or edx, eax|cmp eax, ecx|ret"
CODE = "505a83c00131c9515a83e80109c239c8c3"


def assembly(count):
    source = "|".join("L" + str(i) + ":|" + BLOCK for i in range(count))
    return "asm " + source + "\n", "1 " + CODE * count + "\n"


def time_case(command, name, task, data, expected, root):
    start = time.perf_counter()
    run = subprocess.run(command, input=data, text=True, cwd=root, timeout=1000,
                         check=True, stdout=subprocess.PIPE)
    seconds = time.perf_counter() - start
    if run.stdout != expected:
        raise AssertionError((task, len(run.stdout), run.stdout[:80], expected[:80]))
    print(f"{name} {task} {seconds:.6f}s verified {len(expected)} output bytes", flush=True)
    return seconds


def speed(model, engine, name, root):
    loop = "run mov ecx, 24999999|again:|sub ecx, 1|jne again|ret\n"
    result = "50000000 24999998 68 0 0 0 0 65536" + " 0" * 11 + "\n"
    for task, (data, expected) in [
        ("asm200", assembly(20)),
        ("emulate50M", (loop, result)),
        ("asm200k", assembly(20000)),
    ]:
        rust = time_case(model, "rust", task, data, expected, root)
        measured = time_case(engine, name, task, data, expected, root)
        print(f"{task} {name}/rust {measured/rust:.3f}", flush=True)
