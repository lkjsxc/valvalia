"""Model service traffic as dated actions on a sorted calendar.

No executor, polls or registrations. Actions generated during a time slice
go after all previously scheduled actions for that instant. A server action
drains already expired work without advancing time.
"""
from bisect import insort


def simulate(path):
    settings = dict(line.split() for line in path.read_text().splitlines())
    (clients, capacity, batch, spacing, burst, period, duration,
     timeout, attempts, backoff) = map(int, settings.values())
    events = []
    sequence = 0
    requests = []
    backlog = []
    expires = {}
    outcomes = {}
    trace = []
    now = 0
    idle = True
    peak = completed = 0
    tokens = burst
    credited = 0

    def schedule(when, kind, number):
        nonlocal sequence
        sequence += 1
        insort(events, (when, sequence, kind, number))

    def log(who, action, value):
        trace.append(f"{now} {who} {action} {value}\n")

    def admit():
        if backlog and len(requests) < capacity:
            first = backlog[0]
            if not any(e[2:] == ("enter", first) for e in events):
                schedule(now, "enter", first)

    def submit(number):
        nonlocal peak, idle
        requests.append(number)
        peak = max(peak, len(requests))
        log(number // attempts, "queued", number)
        if idle:
            idle = False
            schedule(now, "take", 0)
        admit()

    # The first batch arms its deadlines before later arrivals are dated.
    for who in range(1, clients + 1):
        schedule(0, "arrival", who * attempts)
    while events:
        time, _, action, n = events.pop(0)
        who, index = divmod(n, attempts)
        if action == "deadline" and who in outcomes:
            continue
        now = time
        if action == "arrival":
            start = (who - 1) // batch * spacing
            if start:
                schedule(start, "call", n)
                continue
            action = "call"
        if action == "call":
            log(who, action, n)
            expires[n] = now + timeout
            if len(requests) == capacity or backlog:
                backlog.append(n)
                log(who, "blocked", n)
            else:
                submit(n)
            schedule(expires[n], "deadline", n)
            continue
        if action == "enter":
            if n in backlog and expires[n] > now:
                assert backlog.pop(0) == n
                submit(n)
            continue
        if action == "deadline":
            log(who, "timeout", index + 1)
            if n in backlog:
                backlog.remove(n)
                admit()
            if index + 1 < attempts:
                schedule(now + (index + 1) * backoff, "call", n + 1)
                continue
            log(who, "failed", attempts)
            outcomes[who] = 0
        elif action == "ok":
            log(who, "ok", n)
            outcomes[who] = index + 1
        else:
            if action == "finish":
                completed += 1
                if expires[n] > now:
                    log(0, "reply", n)
                    schedule(now, "ok", n)
                else:
                    log(0, "late", n)
            while True:
                if action != "credit":
                    if not requests:
                        idle = True
                        break
                    n = requests.pop(0)
                    log(0, "take", n)
                    admit()
                action = "take"
                if expires[n] <= now:
                    log(0, "stale", n)
                    continue
                ticks = now // period
                tokens = min(burst, tokens + ticks - credited)
                credited = ticks
                if not tokens:
                    refill = (ticks + 1) * period
                    log(0, "throttle", refill)
                    schedule(refill, "credit", n)
                else:
                    tokens -= 1
                    log(0, "work", n)
                    schedule(now + duration, "finish", n)
                break
        if idle and len(outcomes) == clients:
            log(0, "stop", completed)
            break
    assert len(outcomes) == clients and not backlog and not requests
    good = sum(bool(x) for x in outcomes.values())
    outcomes[0] = completed
    for i in range(clients + 1):
        trace.append(f"{i} result {outcomes[i]}\n")
    trace.append(f"summary {good} {clients-good} {peak} {now}\n")
    return "".join(trace).encode()
