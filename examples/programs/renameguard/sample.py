"""Build and sample the actual native entry. No process name matching."""
from pathlib import Path
import hashlib
import os
import platform
import re
import subprocess
from tempfile import TemporaryDirectory
import time

from check import MAIN, compare
from oracle import session


def sample(exe, work, expected, width):
    peak = samples = 0
    deadline = time.monotonic() + 40
    transcript = work / "observed"
    with transcript.open("wb") as dest:
        cmd = [exe] + ["repeated.py", "repeated.cmd"] * 4
        with subprocess.Popen(cmd, stdout=dest) as child:
            tasks = Path("/proc") / str(child.pid) / "task"
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("native sample")
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                        samples += 1
                    except FileNotFoundError:
                        pass
                    time.sleep(.00025)
                assert child.returncode == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    compare(transcript.read_text(), expected, f"grant {width}")
    assert peak and samples
    print(f"grant={width} slots=2 peak_tasks={peak} samples={samples}")


def check_pair(ir):
    """Follow numeric callee indices in this emitted module, including both arms."""
    functions = re.findall(r'^fn "([^"]+)"[^\n]*\n(.*?)^endfn$', ir.read_text(), re.M | re.S)
    edges = [list(map(int, re.findall(r'^@\S+ call \d+ (\d+)', body, re.M)))
             for _, body in functions]

    def named(ids, prefix):
        found = [i for i in ids if functions[i][0].startswith(prefix)]
        assert len(found) == 1, (prefix, found)
        return found[0]

    dispatch = named(range(len(functions)), "workers::dispatch")
    run = named(range(len(functions)), "workers::run")
    update = named(edges[dispatch], "$std::task::update<")
    spawn = named(edges[update], "$std::task::spawn<")
    join = named(edges[update], "$std::task::join")
    lines = functions[spawn][1].splitlines()
    [at] = [i for i, line in enumerate(lines) if re.fullmatch(r"@\S+ par", line)]
    calls = lines[at+1:at+3]
    assert len(calls) == 2 and all(line.split()[1] == "call" for line in calls)
    arms = [int(line.split()[3]) for line in calls]
    assert arms[0] != arms[1]
    for arm in arms:
        seen = set()
        todo = [arm]
        while todo:
            i = todo.pop()
            if i in seen or i == run:
                continue
            seen.add(i)
            if run in edges[i]:
                break
            todo.extend(edges[i])
        else:
            raise AssertionError(f"arm {arm} does not call workers::run")
    print(f"dispatch={dispatch} update={update} spawn={spawn} join={join} "
          f"site={lines[at]} arms={arms} run={run} sha256={hashlib.sha256(ir.read_bytes()).hexdigest()}")


def main():
    cc = Path(os.environ["VALVALIA_COMPILER"])
    flags = [str(MAIN), "--no-store", "--library-dir", str(cc.parent / "library")]
    print("host", platform.node())
    with TemporaryDirectory(dir="target") as tmp:
        work = Path(tmp).resolve()
        ir = work / "check.vvair"
        subprocess.run([cc, "ir", *flags, "-o", ir], timeout=90, check=True)
        check_pair(ir)
        source = "x=1\n" + "".join(
            f"def f{i}(a):\n    b=a+x\n    return b+x+a+b\n" for i in range(16))
        script = "schedule reverse\n" + "preview 0 renamed\n"*96
        expected = (session(source, script) + "end\n") * 4
        (work / "repeated.py").write_text(source)
        (work / "repeated.cmd").write_text(script)
        for width in (1, 2, 4):
            exe = work / f"sample-{width}"
            subprocess.run([cc, "build", *flags, "--grant", "args", "--grant", "out",
                            "--grant", f"files={work}", "--grant", f"threads={width}",
                            "-o", exe], timeout=100, check=True)
            sample(exe, work, expected, width)
        print("IR and native sampling expected=4 completed=4 missing=0 complete")


if __name__ == "__main__":
    main()
