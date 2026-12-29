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


def summary(added, jobs, percent):
    out = ""
    hit = known = 0
    for path, line in sorted(set(added)):
        counts = [rows[line] for records in jobs.values() for _, p, rows in records
                  if p == path and line in rows]
        known += bool(counts)
        hit += any(counts)
        state = "hit" if any(counts) else "miss" if counts else "unknown"
        out += f"{path} {line} {state}\n"
    verdict = "no-data" if known == 0 else "pass" if hit*100 >= percent*known else "fail"
    return out + f"total {hit}/{known} {len(set(added))-known} {verdict}\n"
