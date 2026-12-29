import sys, shutil
from check import TMP,HERE,command,execute,overlap,compare
engine=sys.argv[1]
mut=TMP / "overlap"
mut.mkdir(parents=True, exist_ok=True)
for path in HERE.glob("*.vva"):
    shutil.copy(path,mut)
p=mut/"search.vva"
old="name.len() >= q.left.len() + q.right.len() && "
s=p.read_text()
assert s.count(old)==1
p.write_text(s.replace(old,""))
case,out=overlap()
data=(case+"\n").encode()
correct=(out+".\n").encode()
print(engine, repr(data), repr(correct))
compare("original",execute(command(engine,HERE/"main.vva"),data),correct)
wrong=execute(command(engine,mut/"main.vva"),data)
print("mutant",repr(wrong))
assert wrong==correct.replace(b"matches 1\n", b"matches 2\nhit 3:aba 1 0 0: 0 4\n",1)
try:
    compare("mutant",wrong,correct)
except AssertionError as err:
    print("complete 2/2 expected difference",err)
else:
    raise AssertionError("unchanged oracle accepted overlap")
