use std::collections::{HashMap,HashSet};

type Rules<'a> = HashMap<char, Vec<&'a str>>;

fn dfs(g: &Rules, empty: &HashSet<char>, stack: String, rule: char) -> Result<(),String> {
    if let Some(i) = stack.find(rule) {
        return Err(format!("cycle {}{rule}", stack[i..].chars().map(|c| format!("{c}>")).collect::<String>()));
    }
    for arm in &g[&rule] {
        for c in arm.chars().take_while(char::is_ascii_uppercase) {
            dfs(g, empty, format!("{stack}{rule}"), c)?;
            if !empty.contains(&c) {break}
        }
    }
    Ok(())
}

fn parse(g: &Rules, rule: char, text: &str, start: usize) -> Result<(usize,String),(usize,String)> {
    let mut failure = (start,String::new());
    'arms: for arm in &g[&rule] {
        let mut at = start;
        let mut kids = vec![];
        for c in arm.chars() {
            if c.is_ascii_uppercase() {
                match parse(g,c,text,at) {
                    Ok((end, child)) => {at=end; kids.push(child);}
                    Err(e) => {
                        record(&mut failure,e.0,e.1);
                        continue 'arms;
                    }
                }
            } else if text[at..].starts_with(c) { at+=1; }
            else {
                record(&mut failure,at,c.to_string());
                continue 'arms;
            }
        }
        let suffix = if kids.is_empty() {String::new()} else {format!("({})",kids.join(","))};
        return Ok((at,format!("{rule}@{start}:{at}{suffix}")));
    }
    Err(failure)
}

pub fn answer(s: &str) -> String {
    let (spec,text)=s.split_once(':').unwrap();
    let mut g=Rules::new();
    let mut order=vec![];
    for piece in spec.split(';') {
        let name=piece.chars().next().unwrap();
        order.push(name);
        if g.insert(name,piece[2..].split('|').collect()).is_some() {return format!("duplicate {name}")}
    }
    for c in spec.chars().filter(char::is_ascii_uppercase) {
        if !g.contains_key(&c) {return format!("unknown {c}")}
    }
    let mut empty=HashSet::new();
    for _ in 0..g.len() {
        for (&c,arms) in &g {
            if arms.iter().any(|a| a.chars().all(|x| empty.contains(&x))) {empty.insert(c);}
        }
    }
    for &c in &order {
        if let Err(e)=dfs(&g,&empty,String::new(),c) {return e}
    }
    match parse(&g,order[0],text,0) {
        Ok((end,tree)) if end==text.len()=>tree,
        Ok((end,_))=>format!("err {end} end"),
        Err((at,c))=>format!("err {at} {c}"),
    }
}

fn record(best:&mut (usize,String),at:usize,token:String){
    if at>best.0 {*best=(at,token);}
    else if at==best.0 {
        let mut all=best.1.split('|').chain(token.split('|')).filter(|s|!s.is_empty()).collect::<Vec<_>>();
        all.sort_unstable();
        all.dedup();
        best.1=all.join("|");
    }
}
