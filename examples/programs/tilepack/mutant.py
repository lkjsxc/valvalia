"""Freeze the stale prefix in a scratch source tree. Keep the fixture and oracle fixed."""
from check import COMPILER, FLAGS, GRANTS, HERE, run, edit_case, solid, results
from oracle import decode
import shutil
import sys
import tempfile
from pathlib import Path


def inspect(row, expected):
    fields = row.split()
    loads, screens = decode(" ".join(fields[fields.index("TP1"):]))
    assert screens == ["00110011","22222222","11111111"]
    assert loads == int(fields[4])
    return loads, row == expected


def test(engine, done):
    query, expected = edit_case(solid("01","22","00"), [(2,0,0,["1111","1111"])])
    data = (HERE/"fixtures/edit.txt").read_text()
    assert data == query+"\n"
    target = HERE.parents[2]/"target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as name:
        scratch = Path(name)
        for path in HERE.glob("*.vva"):
            shutil.copy(path,scratch/path.name)
        edit = scratch/"editor.vva"
        before = edit.read_text()
        old = "plan::stable_prefix(&session.plan, shape.slots, rect.frame)"
        assert before.count(old)==1
        edit.write_text(before.replace(old,"rect.frame"))
        for root,want in [(HERE,(3,True)),(scratch,(4,False))]:
            cmd = [COMPILER,"run",root/"main.vva",*FLAGS,"--engine",engine,*GRANTS]
            actual = run(cmd,data.encode()).decode().strip()
            result = inspect(actual,expected)
            assert result==want,actual
            done.append("original" if root == HERE else "stale")
            print(engine,"pixels exact, loads",result[0],"oracle accepts",result[1],actual)


if __name__ == "__main__":
    with results(f"{sys.argv[1]} mutation", 2) as done:
        test(sys.argv[1], done)
