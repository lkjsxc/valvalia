"""Independent hand-written diff reader and edit-based generator."""
import difflib
import re


def read_patch(text):
    result = []
    for section in text.split("--- ")[1:]:
        _, new, *rows = section.splitlines()
        name = new.removeprefix("+++ ").removeprefix("b/")
        for row in rows:
            if row.startswith("@@"):
                at = int(re.search(r"\+(\d+)", row)[1])
            elif row.startswith("+"):
                result.append((name, at))
                at += 1
            elif row.startswith(" "):
                at += 1
    return sorted(result)


def generated(edits):
    before = []
    after = []
    added = []
    for i, op in enumerate(edits):
        if op != "+":
            before.append(f"old{i}\n")
        if op != "-":
            after.append(f"old{i}\n" if op == "=" else f"new{i}\n")
        if op in "+x":
            added.append(("gen", len(after)))
    return "".join(difflib.unified_diff(before, after, "a/gen", "b/gen", n=1)), added
