"""Optional regeneration from the reviewed standalone adapter, in a fresh output directory."""
import hashlib
import sys
from pathlib import Path

reference, output = map(Path, sys.argv[1:])
fixture = Path(__file__).resolve().parent
adapter = reference / "adapter.py"
if hashlib.sha256(adapter.read_bytes()).hexdigest() != "abb5281ba9146a42f64002bbbed205e5e83bd8bc081e609d076be8dd3f66d926":
    raise SystemExit("unexpected reference adapter")
sys.path.insert(0, str(reference.resolve()))
from adapter import History, RepositoryAdapter
from v1_model import eid

output.mkdir()
origin = bytes.fromhex("a403658e3d267401d8ad884d25bdbb60")
files = {p.relative_to(fixture / "r0").parts: ("file", p.read_bytes())
         for p in (fixture / "r0").rglob("*") if p.is_file()}
history = History(origin)
history.record(files, actor="fixture-anchor", message="exact pinned r0 files")
parent = RepositoryAdapter.empty(history.journal())
(output / "parent.archive").write_bytes(parent.export())
token = hashlib.sha256(b"root-map-birth-token").digest()[:16]
entity = eid(origin, token)
dest = ("notes", "refund-request.json")
data = (fixture / "request/001-refund.json").read_bytes()


def derive(name, repo, declaration):
    result = RepositoryAdapter(repo.export())
    result.apply(declaration, expected=repo.context())
    (output / (name + ".archive")).write_bytes(result.export())
    return result


candidate = derive("candidate", parent, parent.declare_birth(
    "root-map-fixture", token, entity, dest, ("file", data)))
derive("alternate", parent, parent.declare_birth(
    "different-author", token, entity, dest, ("file", data)))
derive("executable", parent, parent.declare_birth(
    "root-map-fixture", token, entity, dest, ("executable", data)))
noop = derive("noop", candidate, candidate.declare_noop("fixture", b"N" * 16))
# The original version survives the no-op. Its journal is not a prefix of the move.
derive("moved", candidate, noop.declare_move("fixture", b"M" * 16, entity, ("moved.json",)))
derive("duplicate", candidate, parent.declare_birth(
    "fixture", b"D" * 16, entity, ("another.bin",), ("file", b"\x00\xffincompatible")))
