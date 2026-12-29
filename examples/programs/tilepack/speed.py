"""Time just the in-program kernels after reading a movie."""
import platform
import oracle


def workloads(lib):
    yield "repeat",lib.solid(*(["01010101"]*7+["22222222"])),2
    strip = "000011112222333300001111"
    yield "scroll",lib.solid(*(strip[i:i+4]*2 for i in range(0,16,2))),2
    before = lib.solid("01010101",*(["22222222"]*6),"00000000")
    yield "late",lib.changed(before,(7,0,0,["11111111"]*4),4,2),2


def counts(lib,frames,k,indexed):
    words,steps = lib.schedule(frames,k)
    needs = [sorted(set(i for i,_ in row)) for row in lib.catalog(frames)[1]]
    remaining = [[t for t,row in enumerate(needs) if i in row] for i in range(len(words))]
    bank = [None]*k
    visits = 0
    for t,(writes,_) in enumerate(steps):
        for slot,i in writes:
            if None not in bank and t+1<len(frames):
                for v in set(bank)-set(needs[t]):
                    if indexed:
                        past = [q for q in remaining[v] if q<=t]
                        remaining[v] = remaining[v][len(past):]
                        visits += len(past)+bool(remaining[v])
                    else:
                        for word in (i for row in needs[t+1:] for i in row):
                            visits += 1
                            if word==v:
                                break
            bank[slot] = i
    packed = sum(not indexed or not t or p!=frames[t-1][j]
                 for t,row in enumerate(frames) for j,p in enumerate(row))
    return packed,visits,lib.cost(steps)


def measure(lib,engine,rust):
    inputs, expected = [], []
    for name,frames,k in workloads(lib):
        text = lib.file_text(frames,k,4)
        for mode in ["full","changed"]:
            inputs.append(lib.request(mode,frames,k,4))
            metrics = counts(lib,frames,k,mode=="changed")
            expected.append((name,mode,metrics,text,lib.screens(frames,4,2)))
    data = ("\n".join(inputs)+"\n").encode()
    timed = [lib.COMPILER,"run",lib.HERE/"speed.vva",*lib.FLAGS,"--engine",engine,
             *lib.GRANTS,"--grant","clock"]
    times = []
    for label,cmd in [("Rust",[rust]),(engine,timed)]:
        result = lib.run(cmd,data).decode().splitlines()
        assert len(result)==len(expected)==6
        for actual,(name,mode,metrics,text,pixels) in zip(result,expected):
            ns,p,v,l,size,body = actual.split(" ",5)
            assert (int(p),int(v),int(l))==metrics,(name,actual,metrics)
            assert int(size)==len(text) and body==text
            assert oracle.decode(body)==(int(l),pixels)
            times.append(f"{label} {name} {mode} packed={p} visits={v} loads={l} bytes={size} ns={ns}")
    print("speed",platform.node(),"expected=12 completed=12 missing=0")
    print(*times,sep="\n")
