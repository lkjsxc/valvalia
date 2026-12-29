"""Reconstruct completed entries from byte zero on every observation."""
from dataclasses import dataclass


class Bad(Exception):
    def __init__(self, job, offset, reason):
        self.data = f"error {job} {offset} {reason}\n".encode()


def parse(job, data, ended):
    rows = []
    offset = 0
    mark = 0
    opened = False
    for line in data.split(b"\n")[:-1]:
        def reject(reason):
            raise Bad(job, offset, reason)
        if len(line) >= 4096:
            reject("long")
        if offset + len(line) >= 65536:
            reject("total")
        if not line:
            reject("blank")
        if line.startswith(b" "):
            if not opened:
                reject("orphan")
            if not all(32 <= b <= 126 for b in line):
                reject("text")
            t, j, i, text = rows[-1]
            rows[-1] = (t, j, i, text + line + b"\n")
            offset += len(line)+1
            continue
        if line.startswith(b"@"):
            if not line.startswith(b"@ ") or not line[2:].isdigit() or int(line[2:]) > 4294967295:
                reject("mark")
            if int(line[2:]) < mark:
                reject("decrease")
            mark = int(line[2:])
            opened = False
            offset += len(line)+1
            continue
        fields = line.split(b" ", 2)
        if not fields[0].isdigit() or int(fields[0]) > 4294967295:
            reject("time")
        if len(fields) != 3 or not fields[2] or len(fields[1]) != 1:
            reject("fields")
        if fields[1] not in (b"I", b"W", b"E"):
            reject("level")
        if not all(32 <= b <= 126 for b in fields[2]):
            reject("text")
        if int(fields[0]) < mark:
            reject("late")
        opened = True
        rows.append((int(fields[0]), job, len(rows), line+b"\n"))
        offset += len(line)+1
    if len(data) > 65536:
        raise Bad(job, offset, "total")
    if len(data)-offset > 4096:
        raise Bad(job, offset, "long")
    if ended and offset != len(data):
        raise Bad(job, offset, "fragment")
    return mark, rows[:-1] if opened and not ended else rows


def encode(row):
    t, job, serial, payload = row
    return f"{t} {job} {serial} {payload.hex()}\n".encode()


def token(chunk):
    if chunk is None:
        return b"!"
    return b"+" + chunk.hex().encode()


def single(name, chunks):
    script = f"log {len(chunks)+1}\n".encode()
    script += b"".join(token(chunk)+b"\n" for chunk in chunks) + b"!\n"
    try:
        data = b""
        for chunk in chunks:
            data += chunk
            parse(0, data, False)
        rows = parse(0, data, True)[1]
        return name, script, b"".join(map(encode, rows))+b"done\n"
    except Bad as exc:
        return name, script, exc.data
