#!/usr/bin/env python3
"""Frozen V1 mapping, rehashed substitutions and exact read-only observations."""
import argparse
import copy
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tools/fixtures/history-birth"
GOLDEN = (FIXTURE / "mapping.json").read_bytes()
PROFILE = json.loads(GOLDEN)
SOURCE = "examples/history/revision.vva"
GRANTS = ["--entry", "inspect_birth_v1", "--grant", "input", "--grant", "output",
          "--grant", "errors", "--grant", "status", "--grant", "root=env:VALVALIA_HISTORY_STATE",
          "--grant", "evidence=env:VALVALIA_HISTORY_EVIDENCE"]
MAGIC = b"VVA-V1-MODEL\0"


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


# Test-only edits of the frozen bytes. Replace every affected content ID so
# inner semantic checks are reached behind intact outer hashes.
def encode(value):
    def word(n):
        return struct.pack(">Q", n)
    if value is None:
        return b"n"
    if isinstance(value, int):
        return b"u" + word(value)
    if isinstance(value, bytes):
        return b"b" + word(len(value)) + value
    if isinstance(value, str):
        return b"s" + encode(value.encode())[1:]
    if isinstance(value, tuple):
        return b"l" + word(len(value)) + b"".join(map(encode, value))
    return b"m" + word(len(value)) + b"".join(encode(k) + encode(value[k])
                                              for k in sorted(value, key=encode))


def decode(raw):
    data = io.BytesIO(raw)

    def read():
        tag = data.read(1)
        if tag == b"n":
            return None
        n, = struct.unpack(">Q", data.read(8))
        if tag == b"u":
            return n
        if tag == b"s":
            return data.read(n).decode()
        if tag == b"b":
            return data.read(n)
        if tag == b"l":
            return tuple(read() for _ in range(n))
        require(tag == b"m", tag)
        return {read(): read() for _ in range(n)}

    value = read()
    require(encode(value) == raw, "noncanonical test input")
    return value


def archive(name):
    return (FIXTURE / (name + ".archive")).read_bytes()


def payload(objects, key):
    raw = objects[key]
    require(raw.startswith(MAGIC) and "sha256:" + sha(raw) == key, key)
    return decode(decode(raw[len(MAGIC):])[3])


def replace(objects, key, value):
    algorithm, domain, version, _ = decode(objects.pop(key)[len(MAGIC):])
    raw = MAGIC + encode((algorithm, domain, version, encode(value)))
    new = "sha256:" + sha(raw)
    objects[new] = raw
    return new


def edit_binding(raw, edit):
    value = decode(raw)
    author, receipt = value["applications"][-1]
    objects = dict(value["objects"])
    binding = payload(objects, receipt)
    edit(binding, objects)
    new = replace(objects, receipt, binding)
    value["applications"] = value["applications"][:-1] + ((author, new),)
    value["objects"] = tuple(sorted(objects.items()))
    return encode(value)


def edit_event(raw, edit):
    value = decode(raw)
    journal = decode(value["v1_journal"])
    event = decode(journal["events"][-1])
    edit(event)
    journal["events"] = journal["events"][:-1] + (encode(event),)
    return encode(dict(value, v1_journal=encode(journal)))


def files(raw):
    events = decode(decode(raw)["v1_journal"])["events"]
    return {"/".join(path).encode(): data for path, _, data in decode(events[-1])["files"]}


def le(n):
    return struct.pack("<Q", n)


def snapshot(directory):
    state = {}
    for path in [directory, *directory.rglob("*")]:
        info = path.lstat()
        state[path.relative_to(directory)] = (
            info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            path.read_bytes() if path.is_file() else None)
    return state


class Cases:
    def __init__(self, directory, command):
        self.directory, self.command = directory, command
        self.root, self.evidence = directory / "state", directory / "evidence"
        self.objects = self.root / "objects"
        self.objects.mkdir(parents=True)
        self.evidence.mkdir()
        # A writable Store would try to open or repair these sentinels.
        for p in (self.root / ".head-next", self.objects / ".stage"):
            p.write_bytes(b"leave alone")
        self.env = dict(os.environ, VALVALIA_HISTORY_STATE=str(self.root),
                        VALVALIA_HISTORY_EVIDENCE=str(self.evidence))
        self.passed = 0
        self.refused = 0

    def put(self, data):
        key = sha(data)
        (self.objects / key).write_bytes(data)
        return bytes.fromhex(key)

    def record(self, tree, parents, requests):
        raw = b"VVAREV01" + le(len(parents)) + b"".join(parents) + le(len(tree))
        for name, data in sorted(tree.items()):
            raw += le(len(name)) + name + self.put(data)
        raw += le(len(requests)) + b"".join(self.put(request) for request in requests)
        return self.put(raw)

    def setup(self, first="parent", second="candidate", *, before=None, after=None,
              parent_requests=(), child_requests=()):
        parent, child = archive(first), archive(second)
        left, right = decode(parent), decode(child)
        (self.evidence / "parent.archive").write_bytes(parent)
        (self.evidence / "candidate.archive").write_bytes(child)
        ref = self.record(files(parent) if before is None else before, (), parent_requests)
        candidate = self.record(files(child) if after is None else after, (ref,), child_requests)
        body = b"VVAHIS01" + le(0) + bytes(32) + ref + le(4) + le(0) + b"demo"
        (self.root / "log").write_bytes(body + hashlib.sha256(body).digest())
        intent, binding = right["applications"][-1]
        return dict(PROFILE, parent_legacy=ref.hex(), child_legacy=candidate.hex(),
                    expected_legacy_tip=sha(body), parent_roots=left["roots"], candidate_roots=right["roots"],
                    parent_archive_sha256=sha(parent), candidate_archive_sha256=sha(child),
                    intent=intent, binding=binding)

    def check(self, mapping, expected="offline_match_resolved"):
        raw = mapping if isinstance(mapping, bytes) else json.dumps(mapping).encode()
        before = snapshot(self.directory)
        result = subprocess.run(self.command, input=raw, capture_output=True, env=self.env)
        require(before == snapshot(self.directory), f"inputs changed during {expected}")
        reply = (expected + " compiler_admission=not_evaluated\n").encode()
        require(result.returncode == 0 and result.stderr == b"" and result.stdout == reply,
                (reply, result.returncode, result.stdout, result.stderr))
        if expected.startswith("refused "):
            self.refused += 1
        else:
            self.passed += 1

    def altered(self, mapping, raw, reason, side="candidate", success="offline_match_resolved"):
        path = self.evidence / (side + ".archive")
        original = path.read_bytes()
        path.write_bytes(raw)
        try:
            changed = dict(mapping, **{side + "_archive_sha256": sha(raw)})
            self.check(changed, "refused " + reason)
        finally:
            path.write_bytes(original)
        self.check(mapping, success)

    def heads(self, mapping):
        log = (self.root / "log").read_bytes()
        tip = log[-32:]
        head = self.root / "head"

        def encoded(index, end, digest):
            body = b"VVAHHD01" + le(index) + le(end) + digest
            return body + hashlib.sha256(body).digest()

        # A complete, checksummed head from a longer history over the same R0.
        child = bytes.fromhex(mapping["child_legacy"])
        record = b"VVAHIS01" + le(1) + tip + child + le(1) + le(5) + b"Abirth"
        ahead = encoded(1, len(log) + len(record) + 32, hashlib.sha256(record).digest())
        valid = encoded(0, len(log), tip)
        for bad in (ahead, encoded(1, len(log), tip), encoded(0, len(log) - 1, tip),
                    encoded(0, len(log), child), valid[:-1] + bytes([valid[-1] ^ 1]),
                    valid[:-1], valid + b"!", b""):
            head.write_bytes(bad)
            self.check(mapping, "refused LEGACY_HEAD")
        head.write_bytes(valid)
        self.check(mapping)
        head.unlink()
        self.check(mapping)

    def mapped(self):
        # Build the golden legacy snapshot from the pinned files independently of both archives.
        tree = {p.relative_to(FIXTURE / "r0").as_posix().encode(): p.read_bytes()
                for p in (FIXTURE / "r0").rglob("*") if p.is_file()}
        child = dict(tree)
        child[b"notes/refund-request.json"] = (FIXTURE / "request/001-refund.json").read_bytes()
        m = self.setup(before=tree, after=child)
        require(m == PROFILE, "frozen legacy records or roots changed")
        require(sha((self.root / "log").read_bytes()) ==
                "c3e22beb1d92fa3c277c8f6f04676c53d1b270ac6bb0b4c53d6036d54552b595", "log bytes")
        require(files(archive("parent")) == tree, "pinned parent files")
        require(files(archive("candidate")) == child, "pinned child files")
        self.check(GOLDEN)
        self.heads(m)
        for side in ("parent_roots", "candidate_roots"):
            for field in ("text", "lineage", "conflicts", "source", "revision"):
                bad = copy.deepcopy(m)
                bad[side][field] = m[side]["source" if field != "source" else "revision"]
                self.check(bad, f"refused ROOT_MAPPING:{side}:{field}")
        self.check(dict(m, child_legacy=m["parent_legacy"]), "refused LEGACY_BINDING")
        self.check(dict(m, expected_legacy_tip=m["parent_legacy"]), "refused LEGACY_BINDING")
        alternate = self.setup(second="alternate")
        self.check(alternate)
        require(alternate["child_legacy"] == m["child_legacy"] and
                alternate["candidate_roots"]["text"] == m["candidate_roots"]["text"], "alternate tree")
        self.check(dict(alternate, candidate_roots=m["candidate_roots"]),
                   "refused ROOT_MAPPING:candidate_roots:lineage")

    def legacy(self):
        m = self.setup()
        self.check(dict(m, binding=m["intent"]), "refused APPLICATION_BINDING")
        self.check(dict(m, intent=m["binding"]), "refused APPLICATION_BINDING")
        self.check(dict(m, parent_legacy=m["child_legacy"]), "refused LEGACY_BINDING")
        self.check(dict(m, candidate_archive_sha256=m["parent_archive_sha256"]),
                   "refused ARCHIVE_DIGEST_MAPPING")
        self.check(dict(m, parent_archive_sha256=m["candidate_archive_sha256"]),
                   "refused ARCHIVE_DIGEST_MAPPING")
        self.check(dict(m, compiler_admission="accepted"), "refused MAPPING_PROFILE")
        self.check(dict(m, pin="0" * 40), "refused MAPPING_PROFILE")
        self.check(dict(m, parent_legacy=m["parent_legacy"].upper()), "refused MAPPING_SHAPE")
        self.check(dict(m, extra=True), "refused MAPPING_SHAPE")
        self.check(b'{"pin":"duplicate",' + GOLDEN[1:], "refused MAPPING_SHAPE")
        self.check(b"[" * 8192, "refused MAPPING_SHAPE")
        self.check(b" " * 8193, "refused MAPPING_SHAPE")
        log = self.root / "log"
        original = log.read_bytes()
        log.write_bytes(original + b"tail")
        self.check(m, "refused LEGACY_RECORD_BYTES")
        log.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        self.check(m, "refused LEGACY_BINDING")
        log.write_bytes(original)
        data = (FIXTURE / "r0/main.vva").read_bytes()
        key = sha(data)
        path = self.objects / key
        path.unlink()
        self.check(m, f"refused object {key} is missing")
        path.write_bytes(data + b"!")
        self.check(m, f"refused object {key} has changed")
        path.write_bytes(data)
        self.check(m)
        for side in ("before", "after"):
            different = files(archive("parent" if side == "before" else "candidate"))
            different[b"main.vva"] += b"\n"
            self.check(self.setup(**{side: different}), "refused COMPLETE_FILES_AND_KINDS")
        for key in ("parent_requests", "child_requests"):
            self.check(self.setup(**{key: (data,)}), "refused UNSUPPORTED_REQUESTS")
        self.check(self.setup(second="executable"), "refused LEGACY_KIND_NOT_REPRESENTABLE")
        self.check(self.setup("candidate", "alternate"), "refused NOT_A_DESCENDANT")
        self.check(self.setup(second="noop"), "refused APPLICATION_COUNT")
        self.check(self.setup("candidate", "candidate"), "refused APPLICATION_COUNT")

    def closure(self):
        m = self.setup()
        raw = archive("candidate")
        value = decode(raw)
        objects = dict(value["objects"])
        author, receipt = value["applications"][-1]
        binding = payload(objects, receipt)
        eid, declaration, witness = binding["birth_bindings"][0]
        for key, kind in ((author, "author-intent"), (declaration, "authored-birth"),
                          (receipt, "application-binding")):
            subset = tuple(pair for pair in value["objects"] if pair[0] != key)
            self.altered(m, encode(dict(value, objects=subset)), "OBJECT_UNAVAILABLE:" + kind)
        self.altered(m, encode(dict(value, authored_bases=())), "AUTHORED_BASE_UNAVAILABLE")
        wrong_key = ((value["roots"]["revision"], value["authored_bases"][0][1]),)
        self.altered(m, encode(dict(value, authored_bases=wrong_key)), "AUTHORED_BASE_KEY_MISMATCH")
        self.altered(m, encode(dict(value, applications=())), "APPLICATION_COVERAGE")
        self.altered(m, encode(dict(value, objects=value["objects"][::-1])), "ARCHIVE_OBJECT_ORDER")
        self.altered(m, raw + b"x", "trailing canonical bytes")
        self.altered(m, raw[:-1], "truncated canonical value")
        self.altered(m, raw[:9] + b"s" + b"\xff" * 8 + raw[18:], "truncated canonical value")
        self.altered(m, raw.replace(b"roots", b"other", 1), "unknown or missing fields")
        self.altered(m, raw.replace(MAGIC, b"!" + MAGIC[1:], 1), "object digest mismatch")
        extra = decode(archive("alternate"))["objects"][0]
        self.altered(m, encode(dict(value, objects=tuple(sorted((*value["objects"], extra))))),
                     "ARCHIVE_OBJECT_CLOSURE")
        extra_base = (value["roots"]["revision"], value["v1_journal"])
        self.altered(m, encode(dict(value, authored_bases=tuple(sorted((*value["authored_bases"], extra_base))))),
                     "AUTHORED_BASE_CLOSURE")
        wrong = dict(value["roots"], revision=m["parent_roots"]["revision"])
        self.altered(m, encode(dict(value, roots=wrong)), "ARCHIVE_ROOTS_MISMATCH")

        def change_slot(b, table):
            d = payload(table, declaration)
            altered = replace(table, declaration, dict(d, operation_ordinal=1))
            b["birth_bindings"] = ((eid, altered, witness),)

        self.altered(m, edit_binding(raw, change_slot), "DECLARATION_ASSOCIATION_MISMATCH")
        self.altered(m, edit_binding(raw, lambda b, _: b.update(birth_bindings=())),
                     "BIRTH_ASSOCIATION_CARDINALITY")
        self.altered(m, edit_binding(raw, lambda b, _: b.update(v1_application=author)),
                     "CONTEXTUAL_BIRTH_MISMATCH")
        self.altered(m, edit_binding(raw, lambda b, _: b.update(author_intent=receipt)),
                     "BINDING_INTENT_MISMATCH")
        sibling = decode(archive("alternate"))["roots"]
        self.altered(m, edit_binding(raw, lambda b, _: b["actual_candidate"].update(source=sibling["source"])),
                     "ADAPTER_BINDING_MISMATCH")
        for side in ("actual_parent", "actual_candidate"):
            for root in m["parent_roots"]:
                def change_root(b, _):
                    b[side][root] = author
                self.altered(m, edit_binding(raw, change_root), "ADAPTER_BINDING_MISMATCH")

        def change_unrelated_file(event):
            first, *rest = event["files"]
            event["files"] = ((*first[:2], first[2] + b"!"), *rest)

        self.altered(m, edit_event(raw, change_unrelated_file), "ADAPTER_JOURNAL_MISMATCH")
        self.altered(m, edit_event(raw, lambda e: e["actions"][0]["at"].update(start=1)),
                     "occurrence byte mismatch")
        self.altered(m, edit_event(raw, lambda e: e.update(base=author)), "stale revision base")
        self.altered(m, edit_event(raw, lambda e: e.update(files=e["files"][::-1])), "noncanonical file order")
        self.altered(m, edit_event(raw, lambda e: e["actions"][0]["at"].update(path=("..",))),
                     "unsupported path form")

    def versions(self):
        self.check(self.setup("candidate", "noop"))
        m = self.setup("candidate", "moved")
        self.check(m)
        move = archive("moved")
        value = decode(move)
        objects = dict(value["objects"])
        author, receipt = value["applications"][-1]
        intent = payload(objects, author)
        late = intent["authored_base"]
        subset = tuple(row for row in value["authored_bases"] if row[0] != late)
        self.altered(m, encode(dict(value, authored_bases=subset)), "AUTHORED_BASE_UNAVAILABLE")
        self.altered(m, edit_binding(move, lambda b, _: b.update(entity_version_mapping=())),
                     "ADAPTER_BINDING_MISMATCH")
        self.altered(m, edit_event(move, lambda e: e["actions"][0].update(previous=author)),
                     "stale entity version")
        # Rehash the author's move with a changed original operand and leave
        # the original base journal available. Its guard must fail first.
        intent["operation"]["previous"] = m["parent_roots"]["lineage"]
        new = replace(objects, author, intent)
        changed = dict(value, applications=value["applications"][:-1] + ((new, receipt),),
                       objects=tuple(sorted(objects.items())))
        self.altered(m, encode(changed), "AUTHORED_VERSION_MISMATCH")
        self.sibling_move(m, move)
        parent = decode(archive("candidate"))
        self.altered(m, encode(dict(parent, objects=())), "OBJECT_UNAVAILABLE:author-intent", "parent")

        m = self.setup("candidate", "duplicate")
        self.check(m, "offline_match_unresolved")
        raw = archive("duplicate")
        value = decode(raw)
        table = dict(value["objects"])
        one, two = [payload(table, key)["birth_bindings"][0] for _, key in value["applications"]]
        require(one[0] == two[0] and one[1] != two[1] and one[2] != two[2], "conflict alternatives")
        self.altered(m, edit_binding(raw, lambda b, _: b.update(birth_bindings=((two[0], two[1], one[2]),))),
                     "CONTEXTUAL_BIRTH_MISMATCH", success="offline_match_unresolved")
        journal = decode(value["v1_journal"])
        journal["events"] += journal["events"][-1:]
        self.altered(m, encode(dict(value, v1_journal=encode(journal))), "unresolved lineage conflicts",
                     success="offline_match_unresolved")

    def sibling_move(self, mapping, move):
        # A genuine sibling has the same EID, bytes and path, but a different
        # version. Supply a move authored there with a matching receipt guard.
        sibling = decode(archive("alternate"))
        binding = payload(dict(sibling["objects"]), sibling["applications"][0][1])
        eid, _, birth = binding["birth_bindings"][0]
        event = decode(decode(sibling["v1_journal"])["events"][-1])
        version = dict(eid=eid, birth=birth, previous=None, at=event["actions"][0]["at"],
                       status="live", relation="birth", intent=binding["v1_application"])
        previous = "sha256:" + sha(MAGIC + encode(("sha256", "entity-version", 1, encode(version))))
        value = decode(move)
        objects = dict(value["objects"])
        author, receipt = value["applications"][-1]
        intent = payload(objects, author)
        bases = dict(value["authored_bases"])
        del bases[intent["authored_base"]]
        bases[sibling["roots"]["revision"]] = sibling["v1_journal"]
        intent.update(authored_base=sibling["roots"]["revision"], authored_source=sibling["roots"]["source"])
        intent["operation"]["previous"] = previous
        new = replace(objects, author, intent)
        changed = dict(payload(objects, receipt), author_intent=new, entity_version_mapping=((eid, previous, previous),))
        ref = replace(objects, receipt, changed)
        value.update(applications=value["applications"][:-1] + ((new, ref),),
                     objects=tuple(sorted(objects.items())), authored_bases=tuple(sorted(bases.items())))
        self.altered(mapping, encode(value), "ENTITY_PRECONDITION")


def authority(compiler):
    report = subprocess.check_output([compiler, "authority", SOURCE, "--library-dir", "library",
                                      "--no-store", *GRANTS], text=True)
    require("root: ReadDirectory " in report and "evidence: ReadDirectory " in report, "read grants")
    reachable = report.split("reachable operations", 1)[1].split("reachable functions", 1)[0]
    operations = set(re.findall(r"^    (\w+)", reachable, re.M))
    # Objects::fetch also has a conservative branch for Directory::open.
    allowed = {"directory_open", "directory_close", "file_read", "file_close", "read_directory_open",
               "read_directory_open_directory", "stdin_read", "stdout_write", "stderr_write", "world_exit_status"}
    require("file_read" in operations and operations <= allowed, ("unexpected effects", operations - allowed))


def writer_cases(work, binary):
    cases = Cases(work / "writer", [binary])
    first = cases.setup()
    log = cases.root / "log"
    mapping = cases.evidence / "mapping.json"
    mapping.write_bytes(GOLDEN)
    steps = 0

    def request(action, m, expected, error=b""):
        nonlocal steps
        line = f"{action} {m['expected_legacy_tip']} {m['child_legacy']} {m['candidate_archive_sha256']}\n"
        before = log.read_bytes()
        result = subprocess.run([binary], input=line.encode(), capture_output=True, env=cases.env)
        require(result.returncode == 0 and result.stdout == (expected + "\n").encode()
                and result.stderr == error, (line, expected, result))
        if not expected.startswith("written "):
            require(log.read_bytes() == before, "unexpected append")
        steps += 1

    def publish(index, action, m):
        before = log.read_bytes()
        event = b"birth-v1\n" + m["candidate_archive_sha256"].encode()
        record = (b"VVAHIS01" + le(index) + bytes.fromhex(m["expected_legacy_tip"])
                  + bytes.fromhex(m["child_legacy"]) + le(len(action)) + le(len(event))
                  + action.encode() + event)
        tip = sha(record)
        request(action, m, f"written {index} {tip}")
        require(log.read_bytes() == before + record + bytes.fromhex(tip), "record bytes")
        require(sha((cases.objects / m["candidate_archive_sha256"]).read_bytes())
                == m["candidate_archive_sha256"], "archive bytes")
        return tip

    request("A", dict(first, child_legacy=first["parent_legacy"]), "not-a-child")
    candidate = cases.evidence / "candidate.archive"
    candidate.write_bytes(archive("alternate"))
    request("A", first, "incomplete", b"incomplete: ARCHIVE_DIGEST_MAPPING\n")
    require(not (cases.objects / sha(archive("alternate"))).exists(), "staged unverified bytes")
    candidate.write_bytes(archive("candidate"))
    staged = cases.objects / first["candidate_archive_sha256"]
    staged.write_bytes(b"damaged")
    request("A", first, "incomplete", f"incomplete: object {staged.name} has changed\n".encode())
    require(staged.read_bytes() == b"damaged", "replaced damaged object")
    staged.unlink()
    tip = publish(1, "A", first)

    # A second application must extend the exact archived lineage at record 1.
    raw = archive("noop")
    value = decode(raw)
    intent, binding = value["applications"][-1]
    child = cases.record(files(raw), (bytes.fromhex(first["child_legacy"]),), ())
    second = dict(first, expected_legacy_tip=tip, parent_legacy=first["child_legacy"],
                  child_legacy=child.hex(), parent_roots=first["candidate_roots"],
                  candidate_roots=value["roots"], intent=intent, binding=binding,
                  parent_archive_sha256=first["candidate_archive_sha256"],
                  candidate_archive_sha256=sha(raw))
    candidate.write_bytes(raw)
    (cases.evidence / "parent.archive").write_bytes(archive("alternate"))
    mapping.write_text(json.dumps(dict(second, parent_archive_sha256=sha(archive("alternate")))))
    request("B", second, "incomplete", b"incomplete: PARENT_ARCHIVE\n")
    (cases.evidence / "parent.archive").write_bytes(archive("candidate"))
    mapping.write_text(json.dumps(second))
    publish(2, "B", second)
    request("A", first, f"recorded 1 {tip}")
    bad = bytearray(log.read_bytes())
    bad[97] ^= 1
    log.write_bytes(bad)
    request("A", first, "damaged", b"damaged: record checksum mismatch\n")
    require(steps == 8, steps)
    print(f"ok history birth writer native: {steps}/8 complete, two linked publications")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", default="target/valvalia")
    args = parser.parse_args()
    compiler = str(Path(args.compiler).resolve())
    os.chdir(ROOT)
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="history-birth.", dir=ROOT / "target") as work:
        work = Path(work)
        binary = work / "inspect"
        subprocess.run([compiler, "build", SOURCE, "--no-store", "--library-dir", "library",
                        *GRANTS, "-o", binary], check=True)
        authority(compiler)
        cases = Cases(work / "inputs", [binary])
        cases.mapped()
        cases.legacy()
        cases.closure()
        cases.versions()
        require((cases.passed, cases.refused) == (51, 88), "incomplete native replay")
        print(f"ok history birth native: 139/139 complete, {cases.passed} offline matches including repeats, "
              f"{cases.refused} refusals, all inputs unchanged")
        writer = work / "publish"
        subprocess.run([compiler, "build", SOURCE, "--no-store", "--library-dir", "library",
                        "--entry", "publish_birth_v1", *GRANTS[2:], "-o", writer], check=True)
        writer_cases(work, writer)


if __name__ == "__main__":
    main()
