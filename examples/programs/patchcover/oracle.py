"""Tables are (test or '', path, line -> count), supplied before writing LCOV."""


def lcov(table):
    text = ""
    for test, path, rows in table:
        if test:
            text += f"TN:{test}\n"
        text += f"SF:{path}\n"
        text += "".join(f"DA:{k},{v}\n" for k, v in rows.items())
        text += f"LF:{len(rows)}\nLH:{sum(v > 0 for v in rows.values())}\nend_of_record\n"
    return text


def snapshot(added, jobs, defaults):
    from collections import Counter

    result = {}
    for path, line in sorted(set(added)):
        counts = [(test or defaults.get(job, job), rows[line]) for job, records in jobs.items()
                  for test, p, rows in records if p == path and line in rows]
        sums = Counter()
        for name, count in counts:
            sums[name] += count
        result[path, line] = len(counts), +sums
    return result


def totals(data):
    values = list(data)
    known = sum(bool(n) for n, _ in values)
    hit = sum(bool(names) for _, names in values)
    return (f"{hit}/{known} {len(values)-known} {sum(n for n, _ in values)} "
            f"{sum(sum(c.values()) for _, c in values)}")


def summary(added, jobs, percent, defaults=None):
    lines = snapshot(added, jobs, defaults or {})
    out = ""
    misses = []
    hit = known = 0
    for path in sorted({p for p, _ in lines}):
        group = []
        for (p, line), (n, sums) in lines.items():
            if p != path:
                continue
            group.append((n, sums))
            known += bool(n)
            hit += bool(sums)
            state = "hit" if sums else "miss" if n else "unknown"
            if state == "miss":
                misses.append(list(lines).index((p, line)) + 1)
            out += f"{p} {line} {state} {n} {sum(sums.values())}"
            out += "".join(f" {k}={sums[k]}" for k in sorted(sums))
            if len(sums) == 1:
                out += " sole " + next(iter(sums))
            out += "\n"
        out += f"file {path} {totals(group)}\n"
    verdict = "no-data" if not known else "pass" if hit*100 >= percent*known else "fail"
    out += f"total {totals(lines.values())} {verdict}\n"
    return out + f"misses {len(misses)}" + "".join(f" {i}" for i in misses) + "\n"


def replay(added, events, pct, defaults):
    """Keep only accepted full tables. Revisit every row from scratch."""
    versions, jobs = {}, {}
    out = ""
    for job, version, data in events:
        old = versions.get(job, 0)
        if version < old:
            action = "older"
        elif isinstance(data, str):
            action = "reject " + data
        elif old == version:
            action = "repeat" if jobs[job] == data else "reject 0 conflict"
        else:
            proposed = dict(jobs, **{job: data})
            fresh = snapshot(added, proposed, defaults)
            if any(sum(c.values()) > 2**32-1 for _, c in fresh.values()):
                action = "reject 1 sum"
            else:
                versions[job] = version
                jobs = proposed
                action = "accepted"
        out += f"{job} {version} {action}\n" + summary(added, jobs, pct, defaults)
    return out


def one_record_peak(delays, sizes):
    """The first nonempty block holds one complete record. EOF follows."""
    head = peak = 0
    for now in range(max(delays) + 2):
        staged = sum(size for i, size in enumerate(sizes) if i >= head and delays[i] <= now)
        peak = max(peak, staged)
        while head < len(delays) and delays[head] < now:
            head += 1
    return peak
