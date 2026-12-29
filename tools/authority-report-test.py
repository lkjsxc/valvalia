"""Directory authority reports and a consumer independent of text rendering."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


consumer = Path(__file__).with_name("authority_changes.py")
parse = runpy.run_path(str(consumer))["parse"]
compiler = Path(sys.argv[1]).resolve()
producer = hashlib.sha256(compiler.read_bytes()).hexdigest()
successes = refusals = 0


def write_grants(program, *values):
    grants = ",\n".join("    " + json.dumps(value, ensure_ascii=False) for value in values)
    (program / "program.vva").write_text(
        'const SOURCE: &str = "main.vva";\nconst ENTRY: &str = "main";\n'
        f'const GRANTS: &[&str] = &[\n{grants}\n];\nconst CASES: &[&str] = &[];\n')


def stored_pair(work, fresh, complete_reuse):
    """A new compiler process must reproduce the independently computed answer."""
    cache, fixture = work / "cache", work / "store-fixture"
    if not cache.exists():
        cache.mkdir()
        fixture.write_bytes(os.urandom(32))
    command = [*fresh.args, "--store", cache, "--store-key", fixture, "--stats"]
    command.remove("--no-store")
    result = subprocess.run(command, capture_output=True, env=dict(os.environ, VVA_SELECTOR="never-print-this-value"))
    lines = result.stderr.splitlines(keepends=True)
    diagnostics = b"".join(line for line in lines if not line.startswith((b"VALVALIA_STATS ", b"VALVALIA_STORE_IO ")))
    assert (result.returncode, result.stdout, diagnostics) == (fresh.returncode, fresh.stdout, fresh.stderr), (
        "stored result differs from fresh", command)
    stats, = (json.loads(line[len(b"VALVALIA_STATS "):]) for line in lines if line.startswith(b"VALVALIA_STATS "))
    assert "store_hits" in stats and stats["ir_functions"] == stats["checked_rechecked"] > 0
    assert stats["checked_local_reused"] == stats["checked_reused"] == 0
    if complete_reuse:
        assert stats["front_definitions"] == 0 and stats["front_reused"] > 0
    else:
        assert stats["front_definitions"] > 0


def report(work, program, label, *options):
    global successes
    result = subprocess.run([compiler, "authority", program, "--format", "json-v1", "--no-store", *options],
                            capture_output=True, env=dict(os.environ, VVA_SELECTOR="never-print-this-value"))
    assert result.returncode == 0 and not result.stderr, result.stderr
    assert b"never-print-this-value" not in result.stdout
    data = parse(result.stdout)
    assert data["inputs"]["compiler_sha256"] == producer
    assert data["inputs"]["manifest_sha256"] == hashlib.sha256((program / "program.vva").read_bytes()).hexdigest()
    if label in ("original", "repeat", "wider", "restored", "helper"):
        stored_pair(work, result, label in ("repeat", "wider", "restored"))
    (work / label).write_bytes(result.stdout)
    successes += 1
    return data


def refuse(reason, *args):
    global refusals
    result = subprocess.run([compiler, *args], capture_output=True)
    assert result.returncode == 1 and not result.stdout and reason in result.stderr, result
    refusals += 1
    return result


def compare(work, a, b, valid=True):
    out = subprocess.run([sys.executable, "-I", consumer, work / a, work / b], capture_output=True)
    if valid:
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)
    assert out.returncode != 0 and not out.stdout


def run(work):
    program = work / "program"
    (program / "helper").mkdir(parents=True)
    source, helper = program / "main.vva", program / "helper/mod.vva"
    source.write_text('''mod helper;
pub fn main(mut listen: Listener, mut config: Directory) {
    drop(helper::read(&mut config));
    drop(listen.accept());
    drop(listen.accept());
}
''')
    helper.write_text('pub fn read(root: &mut Directory) -> Result<File, i64> { root.open("value") }\n')
    listen = "listen=127.0.0.1:18080"
    narrow, wide = "config=/etc/papervalboot/example", "config=/etc/papervalboot"
    write_grants(program, listen, narrow)
    original = report(work, program, "original")
    assert original["entry"]["name"] == "main" and not original["entry"]["full_world"]
    assert original["inputs"]["complete"]
    assert original["bindings"][0]["selector"] == {"kind": "ipv4", "address": "127.0.0.1", "port": 18080}
    assert original["bindings"][1] == dict(slot=1, name="config", kind="Directory", configured=narrow,
        origin=dict(kind="manifest", path=str(program / "program.vva"), index=1, line=5),
        selector=dict(kind="absolute_path", path="/etc/papervalboot/example"))
    reads = {r["path"]: r["sha256"] for r in original["inputs"]["reads"]}
    assert reads["helper.vva"] is None and reads["helper/mod.vva"] == hashlib.sha256(helper.read_bytes()).hexdigest()
    ops = [op for f in original["checked"]["functions"] for op in f["operations"]]
    assert len({op["instruction"] for op in ops if op["kind"] == "listener_accept"}) == 2
    assert any(op["kind"] == "file_close" and op["cleanup"] for op in ops)
    text = subprocess.check_output([compiler, "authority", program, "--no-store"]).decode()
    assert f'checked-closure-sha256 {original["checked"]["closure_sha256"]}\n' in text
    assert text.count("    listener_accept\n") == 1
    report(work, program, "repeat")
    write_grants(program, listen, wide)
    wider = report(work, program, "wider")
    assert wider["checked"] == original["checked"]
    assert compare(work, "original", "wider") == [
        dict(kind="binding_changed", slot=1, before=original["bindings"][1], after=wider["bindings"][1]),
        dict(kind="input_changed", field="manifest_sha256", before=original["inputs"]["manifest_sha256"],
             after=wider["inputs"]["manifest_sha256"])]
    assert wider["bindings"][1]["configured"] == wide
    write_grants(program, listen, narrow)
    report(work, program, "restored")
    assert (work / "original").read_bytes() == (work / "repeat").read_bytes() == (work / "restored").read_bytes()
    assert compare(work, "original", "restored") == []
    helper.write_text(helper.read_text().replace("root.open(", "root.open_regular("))
    edited = report(work, program, "helper")
    assert edited["bindings"] == original["bindings"]
    changes = compare(work, "original", "helper")
    assert [(c["operation"], c["before"], c["after"]) for c in changes if c["kind"] == "operation_changed"] == [
        ("directory_open", 1, 0), ("directory_open_regular", 0, 1)]
    assert any(c.get("field") == "reads_sha256" for c in changes)
    assert any(c["kind"] == "checked_closure_changed" for c in changes)
    # A truncated or structurally incomplete reply supplies no comparison.
    raw = (work / "original").read_bytes()
    stale = dict(original["inputs"], reads=original["inputs"]["reads"][:-1])
    for broken in (raw[:-4], b'{"version":1,' + raw[1:], json.dumps(dict(original, version=2)).encode(),
                   json.dumps(dict(original, bindings=[])).encode(),
                   json.dumps(dict(original, inputs=stale)).encode(),
                   json.dumps(dict(original, bindings=[original["bindings"][0]] * 2)).encode()):
        (work / "bad").write_bytes(broken)
        compare(work, "original", "bad", valid=False)
    flag = ["--format", "json-v1"]
    refuse(b"E_USAGE", "check", program, *flag)
    refuse(b"E_USAGE", "authority", source, *flag)
    refuse(b"E_USAGE", "authority", program, *flag, *flag)
    refuse(b"E_USAGE", "authority", program, "--format", "json-v2")
    write_grants(program, listen)
    stored_pair(work, refuse(b"missing --grant config", "authority", program, *flag, "--no-store"), True)
    write_grants(program, listen, narrow, wide)
    stored_pair(work, refuse(b"duplicate grant config", "authority", program, *flag, "--no-store"), True)
    source.write_text("pub fn main(image: Image) {}\n")
    write_grants(program, "image=missing")
    refuse(b"E_CHILD_IMAGE", "authority", program, *flag)
    # Compare admitted descriptor digests with the actual sealed child and its build receipt.
    key, child = work / "fixture", work / "worker"
    key.write_bytes(os.urandom(32))
    receipt = subprocess.check_output([compiler, "build-child", "tests/fixtures/process/worker.vva",
                                       "--image-key", key, "--no-store", "-o", child])
    write_grants(program, f"image={child}")
    image = report(work, program, "image", "--image-key", key)["bindings"][0]["selector"]
    assert image["kind"] == "image" and image["path"] == str(child)
    assert image["image_sha256"] == hashlib.sha256(child.read_bytes()).hexdigest()
    assert f' manifest={image["manifest_sha256"]} '.encode() in receipt
    source.write_text("pub fn main(root: Directory, sock: File, out: Stdout, workers: Threads, env: ReadDirectory) {}\n")
    path = 'data = "雪"\\x\n'
    write_grants(program, "out", "env=env:VVA_SELECTOR", "sock=unix:env:VVA_SELECTOR", "root=" + path)
    selectors = report(work, program, "selectors", "--debug-assertions", "off")
    root, sock, out, workers, env = selectors["bindings"]
    assert not selectors["inputs"]["configuration"]["debug_assertions"]
    assert root["origin"]["index"] == 3 and root["origin"]["line"] == 7 and root["configured"] == "root=" + path
    assert root["selector"] == dict(kind="relative_path", base=str(program), path=str(program / path))
    assert sock["kind"] == "File" and env["kind"] == "ReadDirectory"
    assert sock["selector"] == env["selector"] == dict(kind="environment", name="VVA_SELECTOR")
    assert out["selector"] == {"kind": "none"}
    assert workers["origin"] == {"kind": "default"} and workers["selector"] == dict(kind="threads", width=1)
    write_grants(program)
    source.write_text("pub fn main(world: World) {}\n")
    world = report(work, program, "world")
    assert world["entry"]["full_world"] and world["bindings"][0]["origin"] == {"kind": "implicit"}
    source.write_text("pub fn main() {}\n")
    empty = report(work, program, "empty")
    assert not empty["entry"]["full_world"] and empty["entry"]["parameters"] == empty["bindings"] == []
    source.write_text("pub fn main() {}\npub fn observe(clock: Clock) {}\n")
    write_grants(program, "clock")
    manifest = program / "program.vva"
    manifest.write_text(manifest.read_text().replace('"main"', '"observe"'))
    clock = report(work, program, "clock")
    assert clock["entry"]["name"] == "observe" and clock["bindings"][0]["kind"] == "Clock"
    assert [c["kind"] for c in compare(work, "empty", "clock") if c["kind"] != "input_changed"] == [
        "entry_changed", "parameter_changed", "binding_changed", "checked_closure_changed"]


try:
    with tempfile.TemporaryDirectory(dir=Path("target").resolve()) as directory:
        run(Path(directory))
    assert (successes, refusals) == (10, 7)
except BaseException as problem:
    print(f"authority json-v1 failed: {successes}/10 reports, {refusals}/7 refusals, {problem!r}", file=sys.stderr)
    raise
print(f"authority json-v1 complete: {successes}/10 reports, {refusals}/7 refusals, 6 malformed comparisons rejected, 7 stored/fresh pairs")
