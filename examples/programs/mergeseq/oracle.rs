use std::io::{self, BufRead};

fn clock(w: &[&str]) {
    let v: Vec<usize> = w[1..].iter().map(|s| s.parse().unwrap()).collect();
    let pairs = v[..3].iter().zip(&v[3..]);
    let lt = pairs.clone().any(|(x,y)| x < y);
    let gt = pairs.clone().any(|(x,y)| x > y);
    let order = match (lt, gt) {
        (true,true) => "concurrent",
        (true,false) => "before",
        (false,true) => "after",
        _ => "equal",
    };
    print!("{order} {}", !lt);
    for (x,y) in pairs { print!(" {}", x.max(y)); }
    println!();
}

fn between(a: &[usize], b: &[usize], site: usize, tick: usize) -> Vec<usize> {
    let mut result = vec![];
    for i in 0.. {
        let x = a.get(i).copied().unwrap_or(0);
        let y = if result == b.get(..i).unwrap_or(&[]) {
            b.get(i).copied().unwrap_or(1<<30)
        } else { 1<<30 };
        if y > x+1 {
            result.extend([(x+y)/2, site+1, tick]);
            break;
        }
        result.push(x);
    }
    result
}

use std::collections::BTreeMap;
type Key = Vec<usize>;
#[derive(Clone)]
struct Op {
    site: usize,
    tick: usize,
    key: Key,
    value: Option<char>,
    needs: [usize;8],
}
#[derive(Default,Clone)]
struct Doc {
    ignored: usize,
    pending: Vec<usize>,
    released: Vec<usize>,
    // An insertion-order journal with a separate delete set.
    journal: Vec<Op>,
    rows: BTreeMap<Key, (char,Option<(usize,usize)>)>,
    clock: [usize;8],
}

impl Doc {
    fn send(&mut self,n:usize,ops:&[Op]) {
        if self.clock[ops[n].site] >= ops[n].tick || self.pending.contains(&n) {
            self.ignored+=1;
            return;
        }
        self.pending.push(n);
        while let Some(i) = self.pending.iter().position(|&j| ops[j].needs.iter().zip(self.clock).all(|(&x,y)|x<=y)) {
            let j=self.pending.remove(i);
            self.apply(&ops[j]);
            self.released.push(j);
        }
    }
    fn apply(&mut self, op: &Op) {
        debug_assert!(self.clock.iter().zip(op.needs).all(|(a,b)| *a>=b));
        self.journal.push(op.clone());
        self.clock[op.site] = op.tick;
        match op.value {
            Some(c) => { self.rows.insert(op.key.clone(),(c,None)); }
            None => if let Some(row) = self.rows.get_mut(&op.key) {
                let dot=(op.site,op.tick);
                row.1=Some(row.1.unwrap_or(dot).min(dot));
            },
        }
    }
    fn journal_text(&self) -> String {
        let mut entries:Vec<_>=self.journal.iter().filter(|op|op.value.is_some()).collect();
        entries.sort_by_key(|op| &op.key);
        entries.iter().filter(|op|!self.journal.iter().any(|d|d.value.is_none() && d.key==op.key))
            .map(|op|op.value.unwrap()).collect()
    }
    fn render(&self) -> String {
        let text: String = self.rows.values().filter(|r| r.1.is_none()).map(|r|r.0).collect();
        let sum = text.chars().fold(0usize, |n,c| (n*257+c as usize)%1000000007);
        format!("[{text}] {sum}")
    }
    fn edit(&mut self, site:usize, at:usize, value:Option<char>) -> Option<Op> {
        let keys: Vec<_> = self.rows.iter().filter(|(_,r)|r.1.is_none()).map(|(k,_)| k.as_slice()).collect();
        if at > keys.len() {return None}
        let tick = self.clock[site]+1;
        let key = if value.is_some() {
            let l = keys.get(at.wrapping_sub(1)).copied().unwrap_or_default();
            let r = keys.get(at).copied().unwrap_or_default();
            between(l,r,site,tick)
        } else { keys.get(at)?.to_vec() };
        let op = Op {site,tick,key,value,needs:self.clock};
        self.apply(&op);
        Some(op)
    }
}

fn permutations(order: &mut [usize], at: usize, visit: &mut impl FnMut(&[usize])) {
    if at == order.len() {visit(order);}
    for i in at..order.len() {
        order.swap(i,at);
        permutations(order,at+1,visit);
        order.swap(i,at);
    }
}

fn main() {
    let mut saved:Vec<(usize,usize,Doc)>=vec![];
    let mut cut = None;
    let mut delayed: Vec<(usize,usize)> = vec![];
    let mut docs = vec![Doc::default();8];
    let mut ops: Vec<Op> = vec![];
    let mut ids = vec![vec![]];
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let w: Vec<_> = line.split_whitespace().collect();
        match w[0] {
            "reset" => { docs = vec![Doc::default();8]; ops.clear(); saved.clear(); cut=None; delayed.clear(); }
            "save" => {
                let i:usize=w[1].parse().unwrap();
                println!("saved {} {i} {}",saved.len(),ops.len());
                saved.push((i,ops.len(),docs[i].clone()));
            }
            "inspect" => {
                let k:usize=w[1].parse().unwrap();
                let (s,at,d)=&saved[k];
                print!("snapshot {k} from {s} at {at} {} released",d.render());
                for n in &d.released {print!(" {n}");}
                print!(" waiting");
                for n in &d.pending {print!(" {n}");}
                println!();
            }
            "load" | "join" => {
                let i:usize=w[1].parse().unwrap();
                let k:usize=w[2].parse().unwrap();
                let d=&saved[k].2;
                if w[0]=="join" && (docs[i].clock!=[0;8] || !docs[i].pending.is_empty()) {println!("error occupied")}
                else if docs[i].clock[i]!=d.clock[i] {println!("error reuse")}
                else {docs[i]=d.clone();println!("loaded {i} {k}")}
            }
            "sync" => {
                let s:usize=w[1].parse().unwrap();
                for (n,op) in ops.iter().enumerate() {
                    if (Some(s)==cut)!=(Some(op.site)==cut) {delayed.push((s,n))}
                    else {docs[s].send(n,&ops)}
                }
            }
            "compact" | "sweep" | "size" => {
                let s:usize=w[1].parse().unwrap();
                let mut min=[usize::MAX;8];
                for d in &docs {for (m,t) in min.iter_mut().zip(d.clock) {*m=(*m).min(t);}}
                let rows=&mut docs[s].rows;
                let dead=rows.values().filter(|r|r.1.is_some()).count();
                let keep=|dot:Option<(usize,usize)>|dot.map_or(true,|(i,t)|min[i]<t);
                let blocked=rows.values().filter(|r|r.1.is_some()&&keep(r.1)).count();
                if w[0]=="size" {
                    let digits:usize=rows.keys().map(Vec::len).sum();
                    println!("slots {} dead {dead} blocked {blocked} digits {digits}",rows.len());
                } else if w[0]=="compact" && blocked!=0 {println!("error unstable {blocked}")}
                else {
                    rows.retain(|_,v|keep(v.1));
                    println!("removed {} retained {blocked}",dead-blocked);
                }
            }
            "send" => {
                let s:usize=w[1].parse().unwrap();
                let n:usize=w[2].parse().unwrap();
                if (Some(s)==cut)!=(Some(ops[n].site)==cut) {delayed.push((s,n))}
                else {docs[s].send(n,&ops)}
            }
            "cut" => cut=Some(w[1].parse().unwrap()),
            "heal" => {
                cut=None;
                for (s,n) in delayed.drain(..) {docs[s].send(n,&ops);}
            }
            "ignored" => println!("ignored {}",docs[w[1].parse::<usize>().unwrap()].ignored),
            "queue" => {
                let d=&docs[w[1].parse::<usize>().unwrap()];
                print!("released");
                for n in &d.released {print!(" {n}");}
                print!(" waiting");
                for n in &d.pending {print!(" {n}");}
                println!();
            }
            "search" => {
                let mut digest=0usize;
                let mut count=0;
                let mut answer=Doc::default();
                for op in &ops {answer.apply(op);}
                permutations(&mut (0..ops.len()).collect::<Vec<_>>(),0,&mut |order|{
                    count+=1;
                    for site in 0..8 {
                        let mut d=Doc::default();
                        for &i in order.iter().cycle().skip(site).take(order.len()) {d.send(i,&ops);}
                        assert_eq!(d.render(),answer.render());
                        for b in d.render().bytes() {digest=(digest*131+b as usize)%1000000007;}
                    }
                });
                println!("orders {count} replicas 8 digest {digest} {}",answer.render());
            }
            "orders" => permutations(&mut [0,1,2,3,4,5],0,&mut |order|{
                let mut doc = Doc::default();
                for &i in order {doc.apply(&ops[i]);}
                println!("{}",doc.render());
            }),
            "both" => {
                let d=&docs[w[1].parse::<usize>().unwrap()];
                let text=d.journal_text();
                assert!(d.render().starts_with(&format!("[{text}] ")));
                println!("agree {} {}",d.render(),d.render());
            }
            "show" => println!("{} {}",w[1],docs[w[1].parse::<usize>().unwrap()].render()),
            "ins" | "del" => {
                let site:usize = w[1].parse().unwrap();
                let at = w[2].parse().unwrap();
                let c = w.get(3).and_then(|s|s.chars().next());
                if let Some(op) = docs[site].edit(site, at, c) {
                    let kind = c.map(|c|format!("+{c}")).unwrap_or("-".into());
                    let key = op.key.iter().map(usize::to_string).collect::<Vec<_>>().join(".");
                    println!("op {} {site}:{} {kind} {key}",ops.len(),op.tick);
                    ops.push(op);
                } else {println!("error position")}
            }
            "clock" => clock(&w),
            "id" => {
                let n: Vec<usize> = w[1..].iter().map(|s| s.parse().unwrap()).collect();
                let k = between(&ids[n[2]], &ids[n[3]], n[0], n[1]);
                let rank = ids[1..].iter().filter(|v| **v < k).count();
                println!("{} {}", k.iter().map(usize::to_string).collect::<Vec<_>>().join("."), rank);
                ids.push(k);
            }
            _ => unreachable!(),
        }
    }
}
