"""Independent logical traffic and storage counts from pixel prefix walks."""
from collections import Counter
import re

from oracle import components


def counters(rows, cuts, rule=4, joined=False):
    bounds = [0, *cuts, len(rows[0])]
    strips = len(bounds) - 1
    totals = [v for v, _ in components(rows, rule)]
    closing = Counter(v[5] for v in totals)
    tests = contacts = incoming = outgoing = peak = peak_live = 0
    runs = peak_runs = peak_links = peak_groups = old_count = old_live = 0
    previous = [[] for _ in range(strips)]
    for y, row in enumerate(rows):
        current = [[m.span() for m in re.finditer("#+", row[a:b])]
                   for a, b in zip(bounds, bounds[1:])]
        n = sum(map(len, current))
        runs += n
        local = 0
        for above, here in zip(previous, current):
            for a, b in above:
                for c, d in here:
                    if max(a, c) < min(b, d) + (rule == 8):
                        local += 1
        contacts += local
        tests += local + len(cuts) * (1 if rule == 4 else 3)
        for x in cuts:
            contacts += row[x-1:x+1] == "##"
            if rule == 8 and y:
                contacts += rows[y-1][x-1] == row[x] == "#"
                contacts += rows[y-1][x] == row[x-1] == "#"
        got = 8 * (9 * strips + 2 * n + 3 * local)
        if joined:
            got += 40 * strips
        sent = 8 * (3 * strips + 4 * n)
        incoming += got
        outgoing += sent
        peak = max(peak, got + sent)
        live = sum(v[5] == y + 1 for v, _ in components(rows[:y+1], rule))
        peak_live = max(peak_live, live)
        peak_runs = max(peak_runs, n + old_count)
        peak_links = max(peak_links, old_live + n)
        peak_groups = max(peak_groups, old_live + n + live + closing[y])
        previous, old_count, old_live = current, n, live
    count = len(totals)
    return [f"cost {tests} {contacts} {incoming} {outgoing} {peak} {peak_live}\n",
            f"peaks {peak_runs} {peak_links} {peak_groups}\n",
            f"balance {runs} {runs-count} {count} 0\n"]
