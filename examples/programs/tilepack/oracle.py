"""Read the emitted file as a stream. Check every decoded pixel."""
def decode(text):
    stream = iter(text.split())
    assert next(stream) == "TP1"
    s,w,h,k,n,count = [int(next(stream)) for _ in range(6)]
    dictionary = []
    for _ in range(count):
        data = bytes.fromhex(next(stream))
        assert len(data)==2*s and all((b<<s)%256==0 for b in data)
        rows = [f"{b:08b}"[:s] for b in data]
        dictionary.append(["".join(str(int(x)+2*int(y)) for x,y in zip(a,b))
                           for a,b in zip(rows,rows[s:])])
    slots = {}
    loads = 0
    result = []
    for _ in range(n):
        assert next(stream)=="F"
        seen = set()
        for _ in range(int(next(stream))):
            slot,idx = int(next(stream)),int(next(stream))
            assert slot not in seen and 0<=slot<k and 0<=idx<count
            seen.add(slot)
            slots[slot] = dictionary[idx]
            loads += 1
        assert next(stream)=="D"
        lines = [""]*(s*h)
        for i in range(w*h):
            tile = slots[int(next(stream))]
            f = int(next(stream))
            assert 0<=f<4
            for y,row in enumerate(tile[::-1] if f&2 else tile):
                lines[i//w*s+y] += row[::-1] if f&1 else row
        result.append("".join(lines))
    assert next(stream,None) is None
    return loads,result
