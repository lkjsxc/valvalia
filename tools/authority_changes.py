"""Compare two successful valvalia authority --format json-v1 invocations."""
from collections import Counter
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import re
import sys


def require(ok):
    if not ok:
        raise ValueError("invalid or incomplete authority v1 report")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def fields(obj, **types):
    require(type(obj) is dict)
    for key, expected in types.items():
        require(type(obj[key]) is expected)


def digest(value):
    require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value))


def reads_digest(reads):
    """Reproduce the ordered external input encoding, including absent files."""
    sha = hashlib.sha256(len(reads).to_bytes(8, "little"))
    for read in reads:
        fields(read, root=str, path=str)
        if read["sha256"] is not None:
            digest(read["sha256"])
        for value in (read["root"], read["path"], read["sha256"] or ""):
            data = value.encode("utf-8")
            sha.update(len(data).to_bytes(8, "little"))
            sha.update(data)
    return sha.hexdigest()


def parse(data):
    report = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    fields(report, schema=str, version=int, entry=dict, checked=dict, bindings=list, inputs=dict)
    require(report["schema"] == "valvalia-authority" and report["version"] == 1)
    entry, checked, inputs = report["entry"], report["checked"], report["inputs"]
    fields(entry, manifest=str, source=str, name=str, function=int, full_world=bool, parameters=list)
    require(len(entry["parameters"]) == len(report["bindings"]))
    names, indices = set(), set()
    for slot, (param, binding) in enumerate(zip(entry["parameters"], report["bindings"])):
        fields(param, slot=int, name=str, kind=str)
        fields(binding, slot=int, name=str, kind=str, origin=dict, selector=dict)
        require(param["slot"] == slot and param["name"] not in names)
        names.add(param["name"])
        require(all(binding[k] == param[k] for k in ("slot", "name", "kind")))
        origin, selector = binding["origin"], binding["selector"]
        if origin["kind"] == "manifest":
            fields(origin, path=str, index=int, line=int)
            require(origin["index"] not in indices and origin["path"] == entry["manifest"] and origin["line"] >= 1)
            require(param["kind"] != "World" and type(binding["configured"]) is str)
            indices.add(origin["index"])
            require(binding["configured"].partition("=")[0] == param["name"])
        else:
            require(binding["configured"] is None and
                    (origin["kind"], param["kind"]) in {("implicit", "World"), ("default", "Threads")})
        kind = selector["kind"]
        fields(selector, **{
            "world": {}, "none": {}, "absolute_path": {"path": str},
            "relative_path": {"base": str, "path": str}, "environment": {"name": str},
            "ipv4": {"address": str, "port": int}, "tcp_port": {"port": int},
            "threads": {"width": int}, "image": {"path": str, "image_sha256": str, "manifest_sha256": str},
        }[kind])
        if kind == "image":
            digest(selector["image_sha256"])
            digest(selector["manifest_sha256"])
        if kind == "threads":
            require(selector["width"] > 0)
        require((kind == "world") == (param["kind"] == "World"))
        require((kind == "threads") == (param["kind"] == "Threads"))
    require(indices == set(range(len(indices))))
    require(entry["full_world"] == ([p["kind"] for p in entry["parameters"]] == ["World"]))
    digest(checked["closure_sha256"])
    require(checked["domain"] == "valvalia-checked-closure-diagnostics-1")
    fields(checked, functions=list)
    ids = set()
    for function in checked["functions"]:
        fields(function, id=int, name=str, through_drop=bool, operations=list)
        require(function["id"] not in ids)
        ids.add(function["id"])
        for op in function["operations"]:
            fields(op, kind=str, cleanup=bool, instruction=int, line=int, column=int)
            require(op["source"] is None or type(op["source"]) is str)
    require(entry["function"] in ids)
    fields(inputs, complete=bool, configuration=dict, source_root=str, reads=list)
    fields(inputs["configuration"], debug_assertions=bool, doc=bool, doctest=bool, test=bool, no_library=bool)
    library = inputs["configuration"]["library_directory"]
    require(library is None or type(library) is str)
    for key in ("compiler_sha256", "manifest_sha256", "reads_sha256"):
        digest(inputs[key])
    require(reads_digest(inputs["reads"]) == inputs["reads_sha256"])
    if inputs["complete"]:
        require(inputs["reads"] and all(read["root"].startswith("/") for read in inputs["reads"]))
    return report


def operations(report):
    return Counter((op["kind"], op["cleanup"]) for f in report["checked"]["functions"]
                   for op in f["operations"])


def changes(old, new):
    def changed(kind, before, after, **detail):
        if before != after:
            yield dict(kind=kind, before=before, after=after, **detail)

    for key in ("manifest", "source", "name", "full_world"):
        yield from changed("entry_changed", old["entry"][key], new["entry"][key], field=key)
    for kind, a, b in (("parameter_changed", old["entry"]["parameters"], new["entry"]["parameters"]),
                       ("binding_changed", old["bindings"], new["bindings"])):
        for slot, (before, after) in enumerate(zip_longest(a, b)):
            yield from changed(kind, before, after, slot=slot)
    a, b = operations(old), operations(new)
    for op, cleanup in sorted(a.keys() | b.keys()):
        yield from changed("operation_changed", a[op, cleanup], b[op, cleanup], operation=op, cleanup=cleanup)
    yield from changed("checked_closure_changed", old["checked"]["closure_sha256"], new["checked"]["closure_sha256"])
    for key in ("compiler_sha256", "configuration", "manifest_sha256", "source_root", "reads_sha256", "complete"):
        yield from changed("input_changed", old["inputs"][key], new["inputs"][key], field=key)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python3 tools/authority_changes.py BEFORE.json AFTER.json")
    try:
        left, right = (parse(Path(path).read_bytes()) for path in sys.argv[1:])
        print(json.dumps(list(changes(left, right))))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        sys.exit(f"cannot compare authority reports: {error}")
