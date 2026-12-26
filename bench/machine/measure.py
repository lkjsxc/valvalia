"""Paired process-wide user counters on two Linux x86-64 hosts. No perf binary needed."""

import argparse
import ctypes
import fcntl
import os
from pathlib import Path
import platform
import statistics
import struct
import subprocess
import sys

import check

# Linux perf_event.h. Event 0x1a0's upper nibble goes to config[35:32].
EVENTS = {
    "cycles": (0, 0),
    "instructions": (0, 1),
    "op_cache": (4, 0x02AA),
    "x86_decoder": (4, 0x01AA),
    "no_frontend_slots": (4, 0x1000001A0),
}
LIBC = ctypes.CDLL(None, use_errno=True)
EXPECTED = struct.pack("<Q", check.EXPECTED)  # engine result on fd 3


def counter(pid, kind, config, leader):
    flags = (1 << 5) | (1 << 6)  # exclude kernel and hypervisor
    if leader == -1:
        flags |= 1 | (1 << 2) | (1 << 12)  # disabled, pinned, enable_on_exec
    # attr size 64, read group with time_enabled and time_running.
    attr = (ctypes.c_uint64 * 8)((64 << 32) | kind, config, 0, 0, 11, flags)
    fd = LIBC.syscall(298, ctypes.byref(attr), pid, -1, leader, 8)
    if fd < 0:
        err = ctypes.get_errno()
        raise OSError(err, f"perf_event_open {kind}/{config:#x}: {os.strerror(err)}")
    return fd


def sample(data):
    fd = os.memfd_create("scan", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        if fd <= 3:
            new = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 4)
            os.close(fd)
            fd = new
        if os.write(fd, data) != len(data):
            raise RuntimeError("short image write")
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW |
                    fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
        return count_child(fd)
    finally:
        os.close(fd)


def count_child(image_fd):
    # The shell signals readiness *after* its own exec. Only the second exec
    # enables the group. Pass identical argv[0] to both ELF images.
    cmd = ['bash', '-c', 'printf R; read -r ok && exec -a scan "$1" 3>&1',
           'launch', f'/proc/self/fd/{image_fd}']
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, bufsize=0, env={}, pass_fds=(image_fd,)) as child:
        fds = []
        try:
            if child.stdout.read(1) != b'R':
                raise RuntimeError("child not ready")
            for kind, config in EVENTS.values():
                fds.append(counter(child.pid, kind, config, fds[0] if fds else -1))
            out, error = child.communicate(b"go\n", timeout=10)
            if child.returncode or out != EXPECTED or error:
                raise RuntimeError((child.returncode, out, error))
            size = 8 * (3 + len(EVENTS))
            buf = os.read(fds[0], size)
            if len(buf) != size:
                raise RuntimeError("short read, group not scheduled")
            n, enabled, running, *values = struct.unpack(f"<{3 + len(EVENTS)}Q", buf)
            if n != len(EVENTS) or not running or enabled != running or not all(values):
                raise RuntimeError(("incomplete perf group", n, enabled, running))
            return values
        finally:
            for fd in fds:
                os.close(fd)
            if child.poll() is None:
                child.kill()


def cpuinfo():
    cpus = {}
    for block in Path("/proc/cpuinfo").read_text().strip().split("\n\n"):
        fields = (line.split(":", 1) for line in block.splitlines())
        info = {k.strip(): v.strip() for k, v in fields}
        cpus[int(info["processor"])] = info
    return cpus


def pin(cpu=None):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("requires Linux x86-64")
    if cpu is None:
        cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    info = cpuinfo()[cpu]
    if info["vendor_id"] != "AuthenticAMD" or (info["cpu family"], info["model"]) not in (
            ("26", "68"), ("25", "116")):
        raise RuntimeError("review the PMU event map for this processor")
    return platform.release(), info["model name"], cpu


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", action="store_true", help="compare the baseline to itself")
    args = parser.parse_args()
    kernel, model, cpu = pin()
    print(kernel, model, "cpu", cpu)
    ratios = []
    count = 8
    try:
        images = check.checked_layouts()
        if args.control:
            images[1] = images[0]
        print("baseline vs", "itself" if args.control else "aligned")
        for data in images:
            sample(data)
        for i in range(count):
            order = (0, 1) if i % 2 == 0 else (1, 0)
            pair = {j: sample(images[j]) for j in order}
            ratios.append([100 * (b / a - 1) for a, b in zip(pair[0], pair[1])])
            print("pair", i + 1, *[f"{v:+.6f}%" for v in ratios[-1]])
        for event, values in zip(EVENTS, zip(*ratios)):
            q1, _, q3 = statistics.quantiles(values, method="inclusive")
            print(f"{event:20s} {statistics.median(values):+.5f}% "
                  f"[{q1:+.5f}, {q3:+.5f}] lower={sum(x < 0 for x in values)}")
    finally:
        state = "failed" if sys.exc_info()[0] else "complete"
        print(f"{state} pairs={len(ratios)}/{count} counters={len(EVENTS)}")


if __name__ == "__main__":
    main()
