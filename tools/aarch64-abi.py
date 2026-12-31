"""Check the Linux syscall translation against both kernel header sets using Clang."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# The runtime uses dup3 with zero flags and clone with SIGCHLD for these
# operations. All other entries must have the same name on both sides.
REPLACEMENTS = {"dup2": "dup3", "fork": "clone"}


def calls(text):
    entries = text.split("let number: u64 = match operation {", 1)[1].split("_ =>", 1)[0]
    by_name = {}
    for row in entries.strip().splitlines():
        match = re.fullmatch(r"\s*(\d+) => (\d+), // (\w+)(?: via (\w+))?", row)
        if not match:
            raise ValueError(f"unrecognized syscall row {row!r}")
        source, dest, name, via = match.groups()
        if name in by_name or via != REPLACEMENTS.get(name):
            raise ValueError(f"duplicate or incorrectly labelled syscall {name!r}")
        by_name[name] = (source, dest)
    if not REPLACEMENTS.keys() <= by_name.keys():
        raise ValueError("missing Linux ABI adaptations")
    return by_name


def check(arm, headers, operations):
    code = r"""
#include <asm/unistd.h>
#include <asm/stat.h>
#include <asm/fcntl.h>
#include <linux/eventpoll.h>
#include <linux/signalfd.h>
#define CHECK(expr) _Static_assert((expr), #expr)
#define AT(record, member, offset) CHECK(__builtin_offsetof(struct record, member) == offset)
CHECK(sizeof(void *) == 8);
CHECK(sizeof(struct stat) <= 144);
AT(stat, st_dev, 0);
AT(stat, st_ino, 8);
AT(stat, st_size, 48);
AT(stat, st_mtime, 88);
AT(stat, st_mtime_nsec, 96);
AT(epoll_event, events, 0);
CHECK(sizeof(struct signalfd_siginfo) == 128);
#if defined(__aarch64__)
AT(stat, st_mode, 16);
AT(epoll_event, data, 8);
CHECK(sizeof(struct epoll_event) == 16);
CHECK(O_DIRECT == 0x10000 && O_LARGEFILE == 0x20000);
CHECK(O_DIRECTORY == 0x4000 && O_NOFOLLOW == 0x8000);
#elif defined(__x86_64__)
AT(stat, st_mode, 24);
AT(epoll_event, data, 4);
CHECK(sizeof(struct epoll_event) == 12);
CHECK(O_DIRECT == 0x4000 && O_LARGEFILE == 0x8000);
CHECK(O_DIRECTORY == 0x10000 && O_NOFOLLOW == 0x20000);
#else
#error Unsupported Linux ABI
#endif
"""
    for name, (source, dest) in operations.items():
        call = REPLACEMENTS.get(name, name) if arm else name
        code += f"CHECK(__NR_{call} == {dest if arm else source});\n"
    arch = "aarch64" if arm else "x86_64"
    command = ["clang", f"--target={arch}-linux-gnu", "-x", "c", "-std=c11", "-fsyntax-only"]
    if arm:
        command += ["-nostdinc", "-isystem", headers]
    subprocess.run([*command, "-"], check=True, input=code, text=True)
    print(f"ok {arch} Linux headers, {len(operations)} operations, flags and record layouts")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: aarch64-abi.py AARCH64_LINUX_UAPI_INCLUDE")
    table = calls((ROOT / "src/x86/aarch64.vva").read_text())
    for cross in (False, True):
        check(cross, sys.argv[1], table)
