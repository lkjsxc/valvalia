// Independent reader and repeated-scan comparison. No external crates.
use std::{collections::BTreeMap, io::{self, Read}, fmt::Write};

#[derive(Default)]
struct Heap<'a> {
    objects: BTreeMap<usize, (usize, &'a str)>,
    roots: BTreeMap<&'a str, usize>,
    rules: BTreeMap<usize, (usize, &'a str, usize, usize, bool)>,
    total: usize,
}

fn parse(text: &str) -> Result<Heap<'_>, String> {
    let mut h = Heap::default();
    let mut targets = vec![];
    for (i, line) in text.lines().enumerate() {
        let err = |why: &str| format!("error {} {why}\n", i+1);
        let number = |s: &str, low, high| {
            if !s.bytes().all(|b| b.is_ascii_digit()) {return Err(err("number"))}
            s.parse::<usize>().ok().filter(|n| (low..=high).contains(n)).ok_or(err("range"))
        };
        let id = |s| number(s, 1, 4096);
        let name = |s: &str| {
            (s.len()<=64 && s.bytes().all(|b| b.is_ascii_alphanumeric() || b==95 || b==45))
                .then_some(()).ok_or(err("name"))
        };
        let row: Vec<_> = line.split_whitespace().collect();
        match &row[..] {
            [] => (),
            ["object", obj, bytes, class] => {
                let k = id(obj)?;
                let size = number(bytes,0,4294967295)?;
                name(class)?;
                if h.objects.insert(k,(size,class)).is_some() {return Err(err("duplicate-object"))}
                h.total+=size;
                if h.total>4294967295 {return Err(err("total"))}
            }
            ["root", label, obj] => {
                name(label)?;
                let k = id(obj)?;
                if h.roots.len()==64 {return Err(err("roots"))}
                if h.roots.insert(label,k).is_some() {return Err(err("duplicate-root"))}
                targets.push((i+1,k));
            }
            [kind @ ("weak" | "map" | "edge"), num, from, field, to] => {
                let k = number(num,1,8192)?;
                let src = id(from)?;
                let key=if *kind=="map" {id(field)?} else {name(field)?; 0};
                if key>0 {targets.push((i+1,key))}
                let dst = id(to)?;
                if h.rules.insert(k,(src,field,dst,key,*kind=="weak")).is_some() {return Err(err("duplicate-rule"))}
                targets.extend([(i+1,src),(i+1,dst)]);
            }
            _ => return Err(err("syntax")),
        }
    }
    for (line,k) in targets {
        if !h.objects.contains_key(&k) {return Err(format!("error {line} unknown\n"))}
    }
    if h.objects.is_empty() {return Err("error 1 empty\n".into())}
    Ok(h)
}

fn records(h: &Heap) -> String {
    let mut out = format!("dump {} {} {} {}\n",h.objects.len(),h.total,h.roots.len(),h.rules.len());
    for (k,(s,c)) in &h.objects {writeln!(out,"object {k} {s} {c}").unwrap()}
    for (n,k) in &h.roots {writeln!(out,"root {n} {k}").unwrap()}
    for (k,(a,f,b,key,weak)) in &h.rules {
        if *key!=0 {writeln!(out,"map {k} {a} {key} {b}").unwrap()}
        else {
            let kind=if *weak {"weak"} else {"edge"};
            writeln!(out,"{kind} {k} {a} {f} {b}").unwrap()
        }
    }
    out
}

fn main(){
    let mut data=String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    for block in data.split("\n---\n"){
        let result = parse(block).map(|h| records(&h)).unwrap_or_else(|e|e);
        print!("{result}.\n");
    }
}
