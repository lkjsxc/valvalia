// Standalone comparison, with no shared code or data structures.
use std::fmt::Write;
use std::io::{self, Read};

struct Graph<'a> {
    names: Vec<&'a str>,
    parents: Vec<Vec<usize>>,
}

impl<'a> Graph<'a> {
    fn find(&self, name: &str) -> Option<usize> {
        self.names.iter().position(|&s| s == name)
    }

    fn parse(text: &'a str) -> Result<Self, (usize, &'static str)> {
        let mut g = Graph { names: vec![], parents: vec![] };
        for (i, word) in text.split_ascii_whitespace().enumerate() {
            if i >= 32 { return Err((i, "size")); }
            let (name, list) = match word.split_once(':') {
                Some((n, s)) => (n, Some(s)),
                None => (word, None),
            };
            if name.is_empty() || name.len() > 24 ||
                !name.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b)) {
                return Err((i, "name"));
            }
            if g.find(name).is_some() { return Err((i, "duplicate")); }
            let mut parents = vec![];
            if let Some(s) = list {
                if s.contains(':') || s.is_empty() { return Err((i, "syntax")); }
                for p in s.split(',') {
                    if parents.len() == 12 { return Err((i, "fan-in")); }
                    let x = g.find(p).ok_or((i, "parent"))?;
                    if parents.contains(&x) { return Err((i, "repeated")); }
                    parents.push(x);
                }
            } else if i != 0 { return Err((i, "root")); }
            g.names.push(name);
            g.parents.push(parents);
        }
        let n = g.names.len();
        if n < 2 { return Err((n, "short")); }
        for i in 0..n-1 {
            if !g.parents.iter().any(|p| p.contains(&i)) { return Err((i, "sink")); }
        }
        Ok(g)
    }
    fn graph(&self) -> String {
        let mut s = String::from("graph");
        for (i, name) in self.names.iter().enumerate() {
            write!(s, " {i}={name}(").unwrap();
            for p in &self.parents[i] { write!(s, "{p} ").unwrap(); }
            s.push(')');
        }
        s
    }
}

fn request(line: &str) -> String {
    if line.len() > 16384 { return "error 0 length".into(); }
    let Some((text, script)) = line.split_once('|') else {
        return "error 0 separator".into();
    };
    let g = match Graph::parse(text) {
        Ok(g) => g, Err((i, why)) => return format!("error {i} {why}"),
    };
    let mut out = String::new();
    let mut stats = cost(0,0,0,0);
    let mut previous = None;
    let mut held = None;
    let mut saved = "saved 0.0".to_owned();
    let mut desk = Desk::default();
    let mut e = Evidence::start(&g, 1);
    for (i, command) in script.split(';').enumerate() {
        if i == 96 { return "error 97 commands".into(); }
        if i > 0 { out.push_str(" / "); }
        out.push_str(&match command.split_ascii_whitespace().collect::<Vec<_>>().as_slice() {
            ["graph"] => g.graph(),
            ["causes"] => g.explain(&e.live),
            ["rank"] => e.ranked(&g),
            ["hold",w,b] => match layout(w,b) {
                None => "reject layout".into(),
                Some(_) if held.is_some() => "reject occupied".into(),
                Some(config) => {
                    held=Some((e.run,e.log.len(),config,previous));
                    format!("held {}.{}",e.run,e.log.len())
                }
            },
            ["deliver",fault] => match *fault {
                "slot"|"version"|"missing"|"count"|"size"|"group"|"ok" => match held.take() {
                    None => "reject empty".into(),
                    Some((r,v,_,_)) if (r,v)!=(e.run,e.log.len()) => "reject stale".into(),
                    Some((_,_,(width,budget),base)) => match *fault {
                        "slot"|"version"|"missing" => "reject identity".into(),
                        "ok" => {
                            let (text,slots)=summary(&g,&e,&desk,width,budget);
                            saved=slots;
                let key=(e.run,width,budget);
                let n=e.scores(&g,budget).len();
                let visits=if base==Some(key) {0} else {n*e.live.len()};
                previous=Some(key);
                let count=(0..width).map(|k| shard(&g,&e,width,budget,k).len().min(2)).sum();
                stats=cost(n,visits,width,count); text
                        }
                        _ => "reject contents".into(),
                    }
                },
                _ => "reject fault".into(),
            },
            ["cost"] => stats.clone(),
            ["audit"] => saved.clone(),
            ["round",w,b] => if let Some((width,budget))=layout(w,b) {
                let (text,slots)=summary(&g,&e,&desk,width,budget);
                saved=slots;
                let key=(e.run,width,budget);
                let n=e.scores(&g,budget).len();
                let visits=if previous==Some(key) {0} else {n*e.live.len()};
                previous=Some(key);
                let count=(0..width).map(|k| shard(&g,&e,width,budget,k).len().min(2)).sum();
                stats=cost(n,visits,width,count); text
            } else {"reject layout".into()},
            ["restart"] => {
                previous=None;
                stats=cost(0,0,0,0);
                saved = "saved 0.0".to_owned();
                desk = Desk::default();
                e = Evidence::start(&g,e.run+1);
                format!("restart {}",e.run)
            }
            ["state"] => e.state(&g),
            ["play", b @ ("1"|"2"), order @ ("first"|"last"), tape] => play(&g,b.parse().unwrap(),*order=="last",tape),
            ["plan", b @ ("1"|"2")] => {
                let advice = e.advice(&g,b.parse().unwrap());
                if desk.open.is_empty() {advice} else {format!("{} provisional {advice}",desk.pending(&g,&e))}
            },
            ["pending"] => desk.pending(&g,&e),
            ["issue",b @ ("1"|"2")] => desk.issue(&g,&e,b.parse().unwrap()),
            ["reply",r,t,name,v] => desk.reply(&g,&mut e,r,t,name,v),
            ["singles"] => e.tests(&g),
            [v @ ("pass"|"fail"|"skip"),name] => if desk.open.is_empty() { e.report(&g,name,v) } else {"reject busy".into()},
            _ => format!("reject {} command", i+1),
        });
        if out.len() > 262144 { return format!("error {} output", i+1); }
    }
    out
}

fn main() {
    let mut text = String::new();
    if io::stdin().read_to_string(&mut text).is_err() {
        println!("error 0 encoding");
        return;
    }
    let timing=std::env::args().nth(1).as_deref()==Some("--speed");
    for line in text.lines() {
        if timing {
            let g=Graph::parse(line).unwrap();
            speed::series(&g,false);
            speed::series(&g,true);
        } else { println!("{}", request(line)); }
    }
}

impl Graph<'_> {
    // Walk edges backwards for each independent prediction.
    fn fails(&self, test: usize, cause: usize) -> bool {
        let mut pending = vec![test];
        let mut seen = vec![false; self.names.len()];
        while let Some(id) = pending.pop() {
            if id == cause { return true; }
            if id > cause && !seen[id] {
                seen[id] = true;
                pending.extend(&self.parents[id]);
            }
        }
        false
    }

    fn explain(&self, possible: &[usize]) -> String {
        let mut s = "causes".to_owned();
        for &c in possible {
            let mut node = self.names.len()-1;
            let mut route = vec![self.names[node]];
            while node != c {
                node = *self.parents[node].iter().filter(|&&p| self.fails(p,c)).min().unwrap();
                route.push(self.names[node]);
            }
            route.reverse();
            s.push(' ');
            s.push_str(&route.join(">"));
        }
        s
    }
}

struct Evidence {
    run: usize,
    live: Vec<usize>,
    closed: Vec<bool>,
    log: Vec<String>,
}

impl Evidence {
    fn start(g: &Graph, run: usize) -> Self {
        let n = g.names.len();
        let mut closed = vec![false; n];
        closed[0] = true;
        closed[n-1] = true;
        Self {run, live:(1..n).collect(), closed, log:vec![]}
    }

    fn report(&mut self, g: &Graph, name: &str, value: &str) -> String {
        let Some(id) = g.find(name) else {return "reject unknown".into()};
        if self.closed[id] {return "reject closed".into()}
        let (keep, lost): (Vec<_>, Vec<_>) = self.live.iter().copied().partition(
            |&c| value == "skip" || g.fails(id,c) == (value == "fail"));
        if keep.is_empty() {return "reject conflict".into()}
        self.live = keep;
        self.closed[id] = true;
        let why = lost.iter().map(|&x| g.names[x]).collect::<Vec<_>>().join(",");
        self.log.push(format!("{value}-{name}[{why}]"));
        format!("ok {}", self.log.len())
    }

    fn state(&self, g: &Graph) -> String {
        let live = self.live.iter().map(|&x| g.names[x]).collect::<Vec<_>>().join(" ");
        let mut s = format!("run {} v{} live {live} log", self.run, self.log.len());
        for item in &self.log {write!(s, " {item}").unwrap();}
        s
    }
}

#[derive(Clone, Debug, PartialOrd, Ord, PartialEq, Eq)]
struct Score {
    worst: usize,
    squares: usize,
    ids: Vec<usize>,
    groups: Vec<Vec<usize>>,
}

impl Score {
    fn key(&self) -> (usize,usize,usize,Vec<usize>) {
        (self.worst,self.squares,self.ids.len(),self.ids.clone())
    }

    fn predict(g: &Graph, live: &[usize], ids: Vec<usize>) -> Self {
        let mut groups = vec![vec![]; 1 << ids.len()];
        for &c in live {
            let k = ids.iter().fold(0, |k,&t| k*2 + usize::from(g.fails(t,c)));
            groups[k].push(c);
        }
        let worst = groups.iter().map(Vec::len).max().unwrap();
        let squares = groups.iter().map(|group| group.len().pow(2)).sum();
        Self { worst, squares, ids, groups }
    }

    fn name(&self, g: &Graph) -> String {
        self.ids.iter().map(|&i| g.names[i]).collect::<Vec<_>>().join("+")
    }

    fn detail(&self, g: &Graph) -> String {
        let buckets = self.groups.iter().map(|group| group.iter()
            .map(|&i| g.names[i]).collect::<Vec<_>>().join(",")).collect::<Vec<_>>();
        format!("{}={},{}[{}]", self.name(g), self.worst, self.squares, buckets.join("|"))
    }
}

impl Evidence {
    fn scores(&self, g: &Graph, budget: usize) -> Vec<Score> {
        let mut scores = vec![];
        for i in 0..g.names.len() {
            if !self.closed[i] {
                let single = Score::predict(g,&self.live,vec![i]);
                if single.worst < self.live.len() { scores.push(single); }
            }
        }
        if budget == 2 {
            let n = scores.len();
            for i in 0..n {
                for j in i+1..n {
                    let ids = vec![scores[i].ids[0],scores[j].ids[0]];
                    scores.push(Score::predict(g,&self.live,ids));
                }
            }
        }
        scores
    }

    fn ranked(&self, g: &Graph) -> String {
        let mut scores = self.scores(g,2);
        scores.sort_by_key(Score::key);
        let mut s = "rank".to_string();
        for score in scores { write!(s," {}",score.detail(g)).unwrap(); }
        s
    }

    fn tests(&self, g: &Graph) -> String {
        let mut s = "tests".to_string();
        for score in self.scores(g,1) { write!(s," {}",score.detail(g)).unwrap(); }
        s
    }
}

impl Evidence {
    fn advice(&self,g: &Graph,budget:usize) -> String {
        let mut scores = self.scores(g,budget);
        if self.live.len() == 1 {return format!("cause {}",g.names[self.live[0]])}
        if scores.is_empty() {
            let mut s = String::from("ambiguous");
            for &i in &self.live { write!(s," {}",g.names[i]).unwrap(); }
            s.push_str(" tests");
            for i in 1..g.names.len()-1 {
                let why = if self.closed[i] {"closed"} else if g.fails(i,self.live[0]) {"all-fail"} else {"all-pass"};
                write!(s," {}={why}",g.names[i]).unwrap();
            }
            return s;
        }
        let mut changes = vec![];
        let mut best = None;
        for s in &scores {
            if best.as_ref().is_none_or(|key| s.key() < *key) {
                best = Some(s.key());
                changes.push(s.name(g));
            }
        }
        scores.sort_by_key(Score::key);
        let mut text = format!("choose {}",scores[0].detail(g));
        if let Some(next) = scores.get(1) { write!(text," next {}",next.detail(g)).unwrap(); }
        format!("{text} winners {}",changes.join(" "))
    }
}

#[derive(Default)]
struct Desk {
    next: usize,
    open: std::collections::BTreeMap<usize,usize>,
}

fn number(s:&str) -> Option<usize> {
    if s.len()>9 || !s.bytes().all(|b| b.is_ascii_digit()) {None} else {s.parse().ok()}
}

impl Desk {
    fn pending(&self, g:&Graph, e:&Evidence) -> String {
        let mut s = "pending".to_string();
        for (serial,&id) in &self.open {
            write!(s," {}.{serial}={}",e.run,g.names[id]).unwrap();
        }
        s
    }
    fn issue(&mut self,g:&Graph,e:&Evidence,budget:usize) -> String {
        if !self.open.is_empty() {return "reject busy".into()}
        let Some(best) = e.scores(g,budget).into_iter().min_by_key(Score::key)
            else {return "reject finished".into()};
        for id in best.ids {
            self.next+=1;
            self.open.insert(self.next,id);
        }
        self.pending(g,e)
    }
    fn reply(&mut self,g:&Graph,e:&mut Evidence,r:&str,t:&str,name:&str,v:&str) -> String {
        let (Some(run),Some(serial)) = (number(r),number(t)) else {return "reject number".into()};
        if run != e.run {return "reject run".into()}
        let Some(&id) = self.open.get(&serial) else {return "reject ticket".into()};
        if name != g.names[id] {return "reject revision".into()}
        if !matches!(v,"pass"|"fail"|"skip") {return "reject answer".into()}
        let status = e.report(g,name,v);
        if status.starts_with("ok ") {self.open.remove(&serial);}
        status
    }
}

fn play(g:&Graph, budget:usize, reverse:bool, tape:&str) -> String {
    if tape.len()!=g.names.len()-2 || !tape.bytes().all(|b|b"pfs".contains(&b)){
        return "reject tape".into();
    }
    let mut d = Desk::default();
    let mut e = Evidence::start(g,1);
    let mut text = String::new();
    loop {
        let live = e.live.iter().map(|&i|g.names[i]).collect::<Vec<_>>().join(",");
        write!(text,"[{live}]").unwrap();
        let best = e.scores(g,budget).into_iter().min_by_key(Score::key);
        if !d.open.is_empty() {
            text.push('?');
            if let Some(s) = best { text.push_str(&s.name(g)); }
        } else if let Some(s) = best {
            text.push_str(&s.name(g));
            d.issue(g,&e,budget);
        } else {
            text.push_str(if e.live.len()==1 {"unique"} else {"ambiguous"});
            return text;
        }
        let (&serial,&id) = if reverse {d.open.last_key_value()} else {d.open.first_key_value()}.unwrap();
        let value = match tape.as_bytes()[id-1] { b'p'=>"pass",b'f'=>"fail",_=>"skip" };
        let name = g.names[id];
        write!(text," {name}={value} ").unwrap();
        let status = d.reply(g,&mut e,"1",&serial.to_string(),name,value);
        if status.starts_with("reject") {text.push_str(&status); return text}
    }
}

fn all(n: usize, budget: usize) -> Vec<Vec<usize>> {
    let mut choices: Vec<_> = (1..=n).map(|i|vec![i]).collect();
    if budget == 2 {
        for i in 1..=n {
            for j in i+1..=n {choices.push(vec![i,j]);}
        }
    }
    choices
}

fn layout(w: &str, b: &str) -> Option<(usize, usize)> {
    if matches!(w,"1"|"2"|"3"|"4") && matches!(b,"1"|"2") {
        Some((w.parse().unwrap(),b.parse().unwrap()))
    } else {None}
}

fn shard(g:&Graph,e:&Evidence,slots:usize,budget:usize,slot:usize) -> Vec<Score> {
    all(g.names.len()-2,budget).into_iter().skip(slot).step_by(slots)
        .filter(|ids| ids.iter().all(|&id| !e.closed[id] &&
            e.live.iter().any(|&c|g.fails(id,c)) &&
            e.live.iter().any(|&c|!g.fails(id,c))))
        .map(|ids|Score::predict(g,&e.live,ids)).collect()
}

fn summary(g:&Graph,e:&Evidence,d:&Desk,width:usize,budget:usize) -> (String,String) {
    let mut s = format!("round {}.{}",e.run,e.log.len());
    let mut audit = format!("saved {}.{}",e.run,e.log.len());
    let mut leaders=vec![];
    for k in 0..width {
        let mut scores=shard(g,e,width,budget,k);
        write!(audit," [{k} ").unwrap();
        for score in &scores {
            let masks=score.groups.iter().map(|group|group.iter().map(|&i|1u64<<i).sum::<u64>()
                        .to_string()).collect::<Vec<_>>().join(",");
            write!(audit,"{}={masks} ",score.name(g)).unwrap();
        }
        audit.push(']');
        scores.sort_by_key(Score::key);
        write!(s," [{k} {}",scores.len()).unwrap();
        for score in scores.into_iter().take(2) {
            let sizes=score.groups.iter().map(|v|v.len().to_string()).collect::<Vec<_>>().join(",");
            write!(s," {}={sizes}",score.name(g)).unwrap();
            leaders.push(score);
        }
        s.push(']');
    }
    leaders.sort_by_key(Score::key);
    let mut reference = e.scores(g,budget);
    reference.sort_by_key(Score::key);
    assert!(leaders.iter().take(2).eq(reference.iter().take(2)));
    if !d.open.is_empty() {write!(s," {} provisional",d.pending(g,e)).unwrap();}
    write!(s," {}",e.advice(g,budget)).unwrap();
    (s,audit)
}

mod speed;

fn cost(n:usize,visits:usize,slots:usize,leaders:usize) -> String {
    format!("visits {visits} scores {n} groups {} reply {}",32*n,64*slots+48*n+72*leaders)
}
