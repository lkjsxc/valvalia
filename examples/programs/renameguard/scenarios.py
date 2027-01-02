"""Role assignment and ordering cases for one shared pair of snapshots."""
from pathlib import Path


def requests():
    # Both groups change. Slot one has the earliest conflict in this example.
    src = ("x=1\ndef a():\n    return x\ndef b():\n    return y\n"
           "def c():\n    return y\n")
    yield "simultaneous", src, [
        "preview 0 y", "inject stale", "preview 0 z", "apply 1 0 2",
        "inject content", "preview 0 z", "inject duplicate", "preview 0 z",
        "preview 0 z", "apply 1 0 5", "undo", "apply 1 0 5",
    ]
    # A module read precedes conflicts in both function groups.
    src = "x=1\na=y\ndef f():\n    return y\ndef g():\n    return y\n"
    yield "module-first", src, ["preview 0 y", "preview 0 z", "apply 1 0 2"]
    # A module binding would merge after a conflicting read in a function.
    yield "module-last", "x=1\ndef f():\n    return y\ny=3\n", ["preview 0 y"]
    # Slot one starts idle. A replacement assigns it a new, capturing function.
    src = "x=1\ndef f():\n    return x\na=0\n"
    yield "idle", src, ["preview 0 z", "apply 1 0 1",
                        "replace 3 def g():|    return y", "preview 0 y",
                        "undo", "preview 0 y", "apply 1 3 3"]
    src = (Path(__file__).parent / "fixtures/capture.py").read_text()
    yield "nested", src, ["preview 16 y", "preview 16 longer", "apply 1 0 2", "reopen"]
    yield "reuse", "x=1\ndef f():\n    return missing\ndef g(p):\n    return p\n", [
        "preview 0 longer", "apply 1 0 1", "preview 0 missing",
        "inject stale", "preview 0 z", "preview 0 z", "apply 1 1 4",
        "undo", "undo", "preview 0 missing",
    ]
    # A longer target changes columns as well as the captured identity.
    src = ("def f(x):\n    def g(longer):\n        return x+longer+x\n"
           "    return g(x)\n")
    yield "columns", src, ["preview 6 longer", "preview 6 fine", "apply 1 0 2"]
    # A correctly tagged cache hit can conceal a lost miss or a bad route.
    yield "forged", "x=1\ndef f(p):\n    return p+missing\n", [
        "inject dependency", "preview 0 z", "apply 1 0 1",
        "inject route", "preview 0 z", "apply 1 0 2",
        "preview 0 z", "apply 1 0 3", "replace 1 missing=1", "undo",
    ]
    yield "empty", "a=1\nb=a\n", ["preview 0 b 4 a", "apply 1 0 1"]


def cases():
    for label, src, commands in requests():
        for order in ("serial", "pair", "reverse"):
            script = ""
            for cmd in [f"schedule {order}", *commands]:
                script += cmd + "\naudit\nnames\nslots\nreview\nexplain\nexport\n"
            yield f"{label}-{order}", src, script, None
