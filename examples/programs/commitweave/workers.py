"""Observe two Linux threads on the actual native pack path."""
from pathlib import Path
import os
import subprocess
import time

from oracle import Model

HERE = Path(__file__).resolve().parent


def observe(binary, script, work):
    # Only the executable under test is observed. Use ordinary files so
    # full pipes cannot stall the packer while the parent samples procfs.
    src, dst = work / "jobs", work / "results"
    src.write_bytes(script)
    deadline = time.monotonic() + 45
    observed = 0
    with src.open("rb") as input_file, dst.open("wb") as output_file:
        with subprocess.Popen([binary], stdin=input_file, stdout=output_file) as proc:
            tasks = Path(f"/proc/{proc.pid}/task")
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError(binary)
                    if not observed:
                        for thread in tasks.iterdir():
                            if thread.name == str(proc.pid):
                                continue
                            try:
                                stats = (thread / "schedstat").read_text().split()
                            except (FileNotFoundError, ProcessLookupError):
                                # The worker exited between discovery and sampling.
                                continue
                            if stats:
                                observed = max(observed, int(stats[0]))
                    time.sleep(0.001)
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.wait() != 0:
                raise RuntimeError(f"worker probe exit {proc.returncode}")
    if not observed:
        raise AssertionError("no CPU time observed for a second pack thread")
    print(f"native pack worker observed with {observed} ns CPU time", flush=True)
    return dst.read_bytes()


def run(work):
    # Give each half multiple compressible blobs and enough work for a
    # scheduler tick. An odd count exercises the unequal split in reverse.
    store = work / "worker-store"
    store.mkdir()
    binary = work / "worker-pack"
    cmd = [os.environ["VALVALIA_COMPILER"], "build", HERE / "main.vva",
           "--grant", "input", "--grant", "out", "--grant", f"files={store}",
           "--grant", "threads=2", "-o", binary]
    subprocess.run(cmd, timeout=60, check=True)
    model = Model({})
    commands = []
    for i in range(33):
        data = b"a" * 32768 + bytes([i]) + b"b" * 32768
        commands.append(f"add file{i} {data.hex()}")
    expected = "".join(model.command(line) for line in commands) + model.command("pack")
    script = ("\n".join(commands) + "\npack reverse\n").encode()
    assert observe(binary, script, work) == expected.encode()
    assert (store / "objects.cwp").read_bytes() == model.pack_bytes
