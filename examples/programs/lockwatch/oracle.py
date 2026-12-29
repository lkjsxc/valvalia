"""Expected records from accepted requests in arrival order."""
import re
from copy import deepcopy
from reference import challenge, watch
from reference import Model, edges
from collections import Counter


def parse(line):
    if len(line.encode()) > 128:
        raise ValueError("line")
    words = re.findall(r"[^ \t\n\r\f]+", line)
    if not words or len(words) != dict(begin=2, request=4, finish=2, cancel=2, resolve=1).get(words[0]):
        raise ValueError("syntax")
    op = words[0]
    if op == "resolve":
        return op, 0, "", ""
    if not re.fullmatch("[0-9]+", words[1]) or not 1 <= int(words[1]) <= 999999:
        raise ValueError("id")
    name, mode = (words[2], words[3]) if op == "request" else ("", "")
    if op == "request":
        if not re.fullmatch("[a-zA-Z]{1,20}", name):
            raise ValueError("name")
        if mode not in ("R", "W"):
            raise ValueError("mode")
    return op, int(words[1]), name, mode


def begin(ids, who):
    if who in ids:
        raise ValueError("repeat")
    if len(ids) >= 24:
        raise ValueError("transactions")
    ids.append(who)
    return f"begin {who} {len(ids)}"


def record(ids, op, who, name, mode):
    if op == "begin":
        return begin(ids, who)
    if op == "request":
        return f"request {who} {name} {name.lower()} {mode}"
    if op == "resolve":
        return op
    return f"{op} {who}"


def expected(block, history=None):
    if history is None:
        history = set()
    lines = block.removesuffix("\n").split("\n")
    model = Model()
    special = re.fullmatch(r"(probe|capture) ([0-9]+)", lines[0])
    if special and 1 <= int(special[2]) <= 96:
        mode, target = special[1], int(special[2])
    else:
        mode, target = "", 0
    audit = re.fullmatch(r"audit ([0-9]+) ([0-9]+)", lines[0])
    selected, selected_at, previous, saved = 0, 0, {}, None
    if audit and 1 <= int(audit[1]) <= 999999 and 1 <= int(audit[2]) <= 96:
        selected, selected_at = map(int, audit.groups())
    if not selected and not mode and lines[0] not in ("trace", "replay", "verify", "slots 1", "slots 2", "slots 3", "slots 4"):
        return "error header\n--\n"
    ids, log = [], []
    for at, line in enumerate(lines[1:], 1):
        if at > 96:
            log.append("97 error commands\n")
            break
        try:
            cmd = parse(line)
            if mode == "probe" and target == at:
                old = deepcopy(model)
                result = model.apply(at, *cmd)
                if not history:
                    model = old
                    raise ValueError("prior")
                log.append(challenge(old.requests, model))
            else:
                result = record(ids, *cmd) if lines[0] == "trace" else model.apply(at, *cmd)
                if mode == "capture" and target == at:
                    history.add(at)
        except ValueError as e:
            result = f"error {e}"
        log.append(f"{at} {result}\n")
        if lines[0] != "trace":
            log.extend(model.report())
        if lines[0] == "verify":
            counts = Counter(e[2][0] for e in edges(model.requests))
            log.append("incoming" + "".join(f" {x}={counts[x]}" for x in sorted(model.active)) + "\n")
        if selected:
            previous, text = watch(model, selected, at, previous)
            log.append(text)
            if selected_at == at:
                saved = text
    if selected:
        log.append(f"replay {selected} {selected_at}\n{saved}" if saved is not None else "error audit line\n")
    return "".join(log) + "--\n"
