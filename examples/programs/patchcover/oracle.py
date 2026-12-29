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


def summary(added, jobs, percent, defaults=None):
    defaults = defaults or {}
    out = ""
    hit = known = 0
    misses = []
    for index, (path, line) in enumerate(sorted(set(added)), 1):
        counts = [(test or defaults.get(job, job), rows[line]) for job, records in jobs.items()
                  for test, p, rows in records if p == path and line in rows]
        names = sorted(set(name for name, count in counts if count))
        known += bool(counts)
        hit += bool(names)
        state = "hit" if names else "miss" if counts else "unknown"
        if state == "miss":
            misses.append(index)
        out += f"{path} {line} {state}" + "".join(" " + t for t in names) + "\n"
    verdict = "no-data" if known == 0 else "pass" if hit*100 >= percent*known else "fail"
    out += f"total {hit}/{known} {len(set(added))-known} {verdict}\n"
    return out + f"misses {len(misses)}" + "".join(f" {i}" for i in misses) + "\n"
