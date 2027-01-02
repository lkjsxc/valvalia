"""Binary request streams, published answers and deterministic generated cases."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from random import Random
from struct import Struct

HEADER = Struct("<BBHHI")
MODES = ("hash", "keyed_hash", "derive_key")
SEED = 20270101


@dataclass(frozen=True)
class Case:
    mode: int
    parameter: bytes
    step: int
    width: int
    data: bytes

    def encode(self):
        return HEADER.pack(self.mode, len(self.parameter), self.step, self.width,
                           len(self.data)) + self.parameter + self.data

    def label(self):
        return f"{MODES[self.mode]} input={len(self.data)} step={self.step} output={self.width}"


def official(source):
    doc = json.loads(source)
    parameters = (b"", doc["key"].encode(), doc["context_string"].encode())
    cases, answers = [], []
    for row in doc["cases"]:
        data = bytes(i % 251 for i in range(row["input_len"]))
        for mode, field in enumerate(MODES):
            value = bytes.fromhex(row[field])
            if len(value) != 131:
                raise ValueError("wrong published output length")
            cases.append(Case(mode, parameters[mode], 1024, 131, data))
            answers.append(value[:32] + value)
    if len(cases) != 105:
        raise ValueError("expected 35 published lengths and three modes")
    return cases, answers


def generated():
    random = Random(SEED)
    lengths = (0, 1, 2, 3, 31, 32, 33, 63, 64, 65, 127, 128, 129, 255, 256, 257,
               1023, 1024, 1025, 2047, 2048, 2049, 3071, 3072, 3073, 4095, 4096,
               4097, 5119, 5120, 5121, 8191, 8192, 8193, 16383, 16385)
    widths = (0, 1, 3, 4, 31, 32, 33, 63, 64, 65, 127, 128, 129, 131, 255, 256, 257, 4096)
    steps = (1, 3, 31, 63, 64, 65, 127, 1023, 1024, 1025, 4096)
    cases = []
    for i, n in enumerate(lengths):
        data = random.randbytes(n)
        if n == 64:
            data = bytes(n)
        elif n == 256:
            data = bytes(range(256))
        elif n == 1024:
            data = b"\xff" * n
        context = f"valvalia BLAKE3 specimen {i} π".encode()
        if n == 0:
            context = b""
        elif n == 1025:
            context = b"x" * 255
        for mode, parameter in enumerate((b"", random.randbytes(32), context)):
            step = steps[(i + mode) % len(steps)]
            if n > 1025 and step < 31:
                step = 1023
            cases.append(Case(mode, parameter, step, widths[i % len(widths)], data))
    # Feed the very same message in different pieces on both sides of a chunk.
    for case in [c for c in cases if len(c.data) == 4097]:
        for step in (63, 64, 65, 1023, 1024, 1025, 4096):
            cases.append(replace(case, step=step, width=131))
    digest = sha256(encode(cases)).hexdigest()
    if len(cases) != 129 or digest != "a6a43fc1df184f2bed863450a23a7da2645139c0d9fa9b5ffb5d38e660aac2f9":
        raise ValueError("generated inputs changed")
    return cases


def malformed(cases, answers):
    first, keyed, derive = cases[:3]
    head = first.encode()
    return {
        "short header": (head[:1], b""),
        "last header byte missing": (head[:-1], b""),
        "unknown mode": (replace(first, mode=3).encode(), b""),
        "extra parameter": (replace(first, parameter=b"x").encode(), b""),
        "short key": (replace(keyed, parameter=bytes(31)).encode(), b""),
        "long key": (replace(keyed, parameter=bytes(33)).encode(), b""),
        "bad context": (replace(derive, parameter=b"\xff").encode(), b""),
        "short parameter": (derive.encode()[:-1], b""),
        "zero step": (replace(first, step=0).encode(), b""),
        "large step": (replace(first, step=4097).encode(), b""),
        "large output": (replace(first, width=4097).encode(), b""),
        "short body": (cases[3].encode()[:-1], b""),
        "large missing body": (HEADER.pack(0, 0, 4096, 32, 2**32 - 1), b""),
        "valid then short": (head + cases[4].encode()[:-1], answers[0]),
    }


def encode(cases):
    return b"".join(case.encode() for case in cases)


def describe(cases):
    data = encode(cases)
    return f"{len(cases)} records, {len(data)} bytes, sha256 {sha256(data).hexdigest()}"
