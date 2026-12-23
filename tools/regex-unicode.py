#!/usr/bin/env python3
"""Write library/regex_unicode.vva from a directory of published UCD files.

usage: regex-unicode.py UCD_DIRECTORY > library/regex_unicode.vva
       regex-unicode.py UCD_DIRECTORY --dump    (name, first, last) lines for comparison

The directory holds UnicodeData.txt, Scripts.txt, PropertyValueAliases.txt,
CaseFolding.txt, DerivedCoreProperties.txt and PropList.txt from
https://www.unicode.org/Public/VERSION/ucd/.
"""
import hashlib
import re
import sys
from pathlib import Path

LAST = 0x10FFFF
FILES = ["UnicodeData.txt", "Scripts.txt", "PropertyValueAliases.txt",
         "CaseFolding.txt", "DerivedCoreProperties.txt", "PropList.txt"]
GROUPS = {"L": "Lu Ll Lt Lm Lo", "LC": "Lu Ll Lt", "M": "Mn Mc Me", "N": "Nd Nl No",
          "P": "Pc Pd Ps Pe Pi Pf Po", "S": "Sm Sc Sk So", "Z": "Zs Zl Zp", "C": "Cc Cf Co Cn"}
DERIVED = ["Alphabetic", "Lowercase", "Uppercase"]
ALIASES = {"Alphabetic": ["alpha"], "Lowercase": ["lower"], "Uppercase": ["upper"],
           "White_Space": ["space"]}

# Other names in patterns. A constant computed in the library costs each compilation
# about as much as the rest of this module, so their hashes are written out too.
HASHED = {"KEY_GC": "gc", "KEY_CATEGORY": "generalcategory", "KEY_SC": "sc", "KEY_SCRIPT": "script",
          "ALNUM": "alnum", "ALPHA": "alpha", "ASCII": "ascii", "BLANK": "blank",
          "CNTRL": "cntrl", "DIGITS": "digit", "GRAPH": "graph", "LOWER": "lower",
          "PRINT": "print", "PUNCT": "punct", "SPACES": "space", "UPPER": "upper",
          "WORD_NAME": "word", "XDIGIT": "xdigit", "BRACED_START": "start", "BRACED_END": "end",
          "BRACED_HALF_START": "start-half", "BRACED_HALF_END": "end-half"}


def rows(text):
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if line:
            yield [field.strip() for field in line.split(";")]


def span(field):
    first, _, last = field.partition("..")
    return int(first, 16), int(last or first, 16)


def runs(points):
    """Sorted inclusive runs of a set of scalars; surrogates never belong."""
    out = []
    for point in sorted(points):
        if 0xD800 <= point <= 0xDFFF:
            continue
        if out and out[-1][1] + 1 == point:
            out[-1][1] = point
        else:
            out.append([point, point])
    return out


def normal(name):
    """Loose matching of names: case, spaces, underscores and hyphens do not count."""
    return re.sub(r"[ _-]", "", name).lower()


def fnv(name):
    value = 0xCBF29CE484222325
    for byte in name.encode():
        value = (value ^ byte) * 0x100000001B3 % 2**64
    return value


def load(directory):
    text = {name: (directory / name).read_text(encoding="utf-8") for name in FILES}
    version = re.search(r"Scripts-([0-9.]+)\.txt", text["Scripts.txt"]).group(1)
    category = {}
    first = None
    for fields in rows(text["UnicodeData.txt"].replace("#", "")):
        point = int(fields[0], 16)
        if fields[1].endswith(", First>"):
            first = point
        elif fields[1].endswith(", Last>"):
            category.update(dict.fromkeys(range(first, point + 1), fields[2]))
        else:
            category[point] = fields[2]
    sets = {}
    for point in range(LAST + 1):
        sets.setdefault(category.get(point, "Cn"), set()).add(point)
    sets.pop("Cs", None)
    for name, members in GROUPS.items():
        sets[name] = set().union(*(sets[member] for member in members.split()))
    names = {}
    scripts = {}
    for fields in rows(text["PropertyValueAliases.txt"]):
        if fields[0] == "gc" and fields[1] in sets:
            for name in fields[1:]:
                names[normal(name)] = fields[1]
        elif fields[0] == "sc":
            scripts[fields[2]] = fields[1:]
    script_names = {}
    for fields in rows(text["Scripts.txt"]):
        low, high = span(fields[0])
        sets.setdefault("sc=" + fields[1], set()).update(range(low, high + 1))
        for name in scripts[fields[1]]:
            script_names[normal(name)] = "sc=" + fields[1]
    for source, wanted in (("DerivedCoreProperties.txt", DERIVED), ("PropList.txt", ["White_Space", "Join_Control"])):
        for fields in rows(text[source]):
            if fields[1] in wanted:
                low, high = span(fields[0])
                sets.setdefault(fields[1], set()).update(range(low, high + 1))
    for name in DERIVED + ["White_Space"]:
        for spelling in [normal(name)] + ALIASES[name]:
            names.setdefault(spelling, name)
    sets["Word"] = sets["Alphabetic"] | sets["M"] | sets["Nd"] | sets["Pc"] | sets.pop("Join_Control")
    sets["Any"] = set(range(LAST + 1))
    sets["Assigned"] = sets["Any"] - sets["Cn"]
    sets["ASCII"] = set(range(128))
    for name in ("Any", "Assigned", "ASCII"):
        names[normal(name)] = name
    clash = {name for name in script_names if name in names}
    assert not clash, f"script and category names overlap: {clash}"
    names.update(script_names)
    orbit = {}
    for fields in rows(text["CaseFolding.txt"]):
        if fields[1] in "CS":
            orbit.setdefault(int(fields[2], 16), set()).update({int(fields[0], 16), int(fields[2], 16)})
    folds = sorted((a, b) for members in orbit.values() for a in members for b in members if a != b)
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(text[name].encode("utf-8"))
    return version, digest.hexdigest(), sets, names, folds


def number(value):
    """Low digit first, five bits per printable byte; the sixth bit continues."""
    out = ""
    while True:
        digit = value & 31
        value >>= 5
        code = digit + (32 if value else 0) + 35
        out += chr(code + (code >= 92))
        if not value:
            return out


def fold_runs(folds):
    """(first, count, stride, distance): scalar first + k * stride also matches itself + distance."""
    out = []
    by_distance = {}
    for a, b in folds:
        by_distance.setdefault(b - a, []).append(a)
    for distance, points in by_distance.items():
        at = 0
        while at < len(points):
            stride = points[at + 1] - points[at] if at + 1 < len(points) else 1
            stride = stride if stride in (1, 2) else 1
            end = at
            while end + 1 < len(points) and points[end + 1] - points[end] == stride:
                end += 1
            out.append((points[at], end - at + 1, stride, distance))
            at = end + 1
    return sorted(out)


def tree(cases, depth=1):
    pad = "    " * depth
    if len(cases) == 1:
        key, value = cases[0]
        return f"{pad}if hash == {key:#x}u64 {{ {value}usize }} else {{ 0usize }}\n"
    half = len(cases) // 2
    return (f"{pad}if hash < {cases[half][0]:#x}u64 {{\n" + tree(cases[:half], depth + 1)
            + f"{pad}}} else {{\n" + tree(cases[half:], depth + 1) + f"{pad}}}\n")


def main():
    version, digest, sets, names, folds = load(Path(sys.argv[1]))
    if sys.argv[2:] == ["--dump"]:
        for name in sorted(sets):
            for low, high in runs(sets[name]):
                print(name, low, high)
        for a, b in folds:
            print("fold", a, b)
        return
    fixed = ["Word", "Nd", "White_Space"]
    order = fixed + sorted(set(sets) - set(fixed))
    table, starts = "", []
    for name in order:
        starts.append(len(table))
        previous = 0
        for low, high in runs(sets[name]):
            table += number(low - previous) + number(high - low)
            previous = high
    starts.append(len(table))
    folding, previous = "", 0
    for first, count, stride, distance in fold_runs(folds):
        folding += (number(first - previous) + number((count - 1) * 2 + stride - 1)
                    + number(abs(distance) * 2 + (distance < 0)))
        previous = first
    cases = sorted((fnv(name), order.index(target) + 1) for name, target in names.items())
    assert len({key for key, _ in cases}) == len(cases), "property name hashes collide"
    print(f"""//! Unicode {version} classes and simple case folding for std::regex.
//! Generated by tools/regex-unicode.py from the published Unicode Character Database;
//! SHA-256 of its six input files in order: {digest}.
//! Unicode Data Files and Software License: https://www.unicode.org/license.txt

/// Runs of each class: distance from the previous run's end, then length less one.
pub(crate) static RUNS: &[u8] = b"{table}";
/// Start of each class in RUNS, then the end of the last one, six decimal digits each.
pub(crate) static STARTS: &[u8] = b"{''.join(f'{start:06d}' for start in starts)}";
/// Runs of scalars with another scalar of the same simple folding.
pub(crate) static FOLDS: &[u8] = b"{folding}";
/// Classes behind \\w, \\d and \\s.
pub(crate) const WORD: usize = 1usize;
pub(crate) const DIGIT: usize = 2usize;
pub(crate) const SPACE: usize = 3usize;
/// The first script; categories and binary properties come before it.
pub(crate) const SCRIPTS: usize = {next(i for i, name in enumerate(order) if name.startswith("sc=")) + 1}usize;

/// Hashes of the other names a pattern can have.
{chr(10).join(f'pub(crate) const {name}: u64 = {fnv(text):#x}u64;' for name, text in HASHED.items())}

/// The class with this name hash, or 0. Names hash with 64-bit FNV-1a after
/// removing spaces, underscores and hyphens and lowering ASCII letters.
pub(crate) const fn class_named(hash: u64) -> usize {{""")
    print(tree(cases) + "}")


if __name__ == "__main__":
    main()
