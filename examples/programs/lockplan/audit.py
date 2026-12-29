"""Reconstruct waiters and grouped cache requests from observed trace lines."""
from collections import Counter


def audit(text):
    for batch in text.split(".\n"):
        if batch.startswith(("ask ", "done ")):
            trace(batch.split("\nproject ", 1)[0].splitlines())


def trace(lines):
    live, numbers, pending = {}, Counter(), Counter()
    loaded, finished = set(), set()
    shared = any(line.startswith("reads ") for line in lines)
    retired = set()
    accepted = cancelled = ignored = 0
    for line in lines:
        op, *args = line.split()
        if op in ("ask", "accept"):
            pid, seq, name, version = args
            key = (name, int(version))
            assert pid not in finished
            if op == "ask":
                assert pid not in live
                numbers[pid] += 1
                assert int(seq) == numbers[pid]
                live[pid] = (seq, key)
                if shared:
                    pending[key] += 1
            else:
                accepted += 1
                assert live.pop(pid) == (seq, key)
                assert not shared or key in loaded
        elif op in ("read", "hit"):
            name, v, count = args
            key = name, int(v)
            assert pending.pop(key) == int(count)
            assert (key in loaded) == (op == "hit")
            loaded.add(key)
        elif op == "ignore":
            ignored += 1
            dest, tag, source, seq, name, version = args
            assert tag == "reply"
            assert source != dest or live.get(dest) != (seq, (name, int(version)))
        elif op in ("hold", "cancel"):
            pid, seq = args
            # A held genuine reply can still be queued after cancellation.
            if op == "hold" and (pid, seq) in retired:
                continue
            assert live[pid][0] == seq
            if op == "cancel":
                retired.add((pid, seq))
                cancelled += 1
                del live[pid]
        elif op == "done":
            pid, = args
            assert pid not in live and pid not in finished
            finished.add(pid)
        elif op == "drained":
            assert not live and not pending
            assert sum(numbers.values()) == accepted + cancelled
            assert list(map(int, args[::2])) == [
                sum(numbers.values()), accepted, cancelled, ignored, len(finished)]
        elif op == "reads":
            assert int(args[0]) == len(loaded)
        else:
            raise AssertionError(line)
    assert not pending and not live
