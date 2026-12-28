"""Check ordered fork/join and witness native worker tasks on Linux."""
from pathlib import Path
import re
import subprocess
import time


def compare(cmd, folder):
    folder.mkdir()
    names = [f"part-{i}" for i in range(8)]
    for i, name in enumerate(names):
        data = f"task-{i:03d} ready\nwait\nTASK-{i+10} TASK-{i+20}\n\n"
        if i % 2:
            data += f"tail task-{i+40}"
        (folder / name).write_text(data)

    pattern = "(?i)task-[0-9]+"
    count = 0
    for matcher in ("--sim", "--dfa"):
        for paths in (names, [*reversed(names), names[0]]):
            # Separate reference pass. This particular pattern has no
            # ambiguity between greedy ordered and longest selection.
            expected = []
            for name in paths:
                for line_no, line in enumerate((folder / name).read_text().splitlines(), 1):
                    for m in re.finditer(pattern, line):
                        expected.append(f"{name}:{line_no}:{m[0]}\n")
            answer = "".join(expected).encode()
            for width in (1, 8):
                args = [*cmd, "--grant", f"files={folder}", "--grant", f"threads={width}",
                        "--", matcher, "-no", pattern, *paths]
                got = subprocess.check_output(args, timeout=120)
                if got != answer:
                    raise AssertionError((matcher, width, paths, got, answer))
                count += 1
            print(f"{matcher} {len(paths)} files widths 1 and 8 matched {len(expected)} records")
    return count


def observe(executable, names):
    # No shell or compiler in this process. Count only tasks belonging
    # to the emitted program, and do not inspect process arguments.
    args = [executable, "--dfa", "-c", "(ab|z)c", *names]
    peak = 0
    deadline = time.monotonic() + 60
    with subprocess.Popen(args, stdout=subprocess.PIPE) as child:
        tasks = Path(f"/proc/{child.pid}/task")
        try:
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise TimeoutError("thread observation")
                try:
                    peak = max(peak, len(list(tasks.iterdir())))
                except FileNotFoundError:
                    break
                time.sleep(0.0005)
            data, _ = child.communicate(timeout=5)
            if child.returncode:
                raise AssertionError((executable, child.returncode))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    return data, peak


def native_threads(cc, ir, temp):
    folder = temp / "longer"
    folder.mkdir()
    names = [f"file-{i}" for i in range(8)]
    expected = []
    for i, name in enumerate(names):
        data = b"zzzab" * 32768 + (b"c" if i % 2 else b"d") + b"\n"
        (folder / name).write_bytes(data)
        hits = sum(bool(re.search(rb"(ab|z)c", line)) for line in data.splitlines())
        expected.append(f"{name}:{hits}\n")
    answer = "".join(expected).encode()
    for width in (1, 8):
        exe = temp / f"width-{width}"
        subprocess.run([cc, "build", ir, "--grant", "args", "--grant", "out",
                        "--grant", f"files={folder}", "--grant", f"threads={width}",
                        "-o", exe], check=True, timeout=120)
        actual, peak = observe(exe, names)
        if actual != answer:
            raise AssertionError((width, actual, answer))
        print(f"native DFA width={width} observed peak tasks={peak}, counts agree")
        if not 1 <= peak <= width or (width > 1 and peak == 1):
            raise AssertionError("native concurrency not witnessed")
    return 2
