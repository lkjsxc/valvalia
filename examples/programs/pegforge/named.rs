use std::collections::{BTreeSet,HashMap,HashSet};

type Rules = HashMap<char, Vec<Vec<(char,char)>>>;
type Miss = (usize,BTreeSet<String>);

fn tokenize(arm:&str)->Vec<(char,char)> {
    let mut parts=vec![];
    let mut iter=arm.chars().peekable();
    while let Some(c)=iter.next() {
        if matches!(c,'&'|'!') {
            parts.push((iter.next().unwrap(),c));
        } else {
            let mode=iter.next_if(|next| matches!(next,'*'|'+'|'?')).unwrap_or(' ');
            parts.push((c,mode));
        }
    }
    parts
}

fn skips(pair:(char,char), empty:&HashSet<char>)->bool{
    matches!(pair.1,'?'|'*'|'!'|'&') || empty.contains(&pair.0)
}

fn dfs(g:&Rules, empty:&HashSet<char>, stack:String, rule:char)->Result<(),String> {
    if let Some(i)=stack.find(rule) {
        return Err(format!("cycle {}{rule}",stack[i..].chars().map(|c| format!("{c}>")).collect::<String>()));
    }
    for arm in &g[&rule] {
        for &pair in arm {
            if pair.0.is_ascii_uppercase() {
                dfs(g, empty, format!("{stack}{rule}"), pair.0)?;
            }
            if !skips(pair,empty){break}
        }
    }
    Ok(())
}

fn miss(at:usize,name:&str)->Miss {
    (at,BTreeSet::from([name.into()]))
}

fn atom(g:&Rules,c:char,text:&str,at:usize)->Result<(usize,String),Miss>{
    if c.is_ascii_uppercase() {parse(g,c,text,at)}
    else if text[at..].starts_with(c){Ok((at+1,String::new()))}
    else {Err(miss(at,&c.to_string()))}
}

fn attempt(g:&Rules,arm:&[(char,char)],text:&str,mut at:usize)->Result<(usize,Vec<String>),Miss>{
    let mut kids=vec![];
    for &(c,kind) in arm {
        if matches!(kind,'&'|'!'){
            if atom(g,c,text,at).is_ok() != (kind=='&'){
                return Err(miss(at, if kind=='&' {"lookahead"} else {"exclusion"}));
            }
            continue;
        }
        let mut required=matches!(kind,'+'|' ');
        loop {
            match atom(g,c,text,at){
                Err(e) if required=>return Err(e),
                Err(_)=>break,
                Ok((end,child))=>{
                    if !child.is_empty(){kids.push(child)}
                    if at==end && matches!(kind,'+'|'*'){return Err(miss(at,"progress"))}
                    at=end;
                    if matches!(kind,'?'|' '){break}
                    required=false;
                }
            }
        }
    }
    Ok((at,kids))
}

fn parse(g:&Rules, rule:char, text:&str, start:usize)->Result<(usize,String),Miss> {
    let mut failure=(start,BTreeSet::new());
    for arm in &g[&rule] {
        match attempt(g,arm,text,start){
            Err(e)=>{
                if e.0>failure.0 {failure=e}
                else if e.0==failure.0 {failure.1.extend(e.1)}
            }
            Ok((at,kids))=>{
                let suffix=if kids.is_empty(){String::new()}else{format!("({})",kids.join(","))};
                return Ok((at,format!("{rule}@{start}:{at}{suffix}")));
            }
        }
    }
    Err(failure)
}

pub fn answer(s:&str)->String {
    let (spec,text)=s.split_once(':').unwrap();
    let mut g=Rules::new();
    let mut order=vec![];
    for piece in spec.split(';') {
        let name=piece.chars().next().unwrap();
        order.push(name);
        if g.insert(name,piece[2..].split('|').map(tokenize).collect()).is_some() {return format!("duplicate {name}")}
    }
    for c in spec.chars().filter(char::is_ascii_uppercase) {
        if !g.contains_key(&c) {return format!("unknown {c}")}
    }
    let mut empty=HashSet::new();
    for _ in 0..g.len() {
        for (&c,arms) in &g {
            if arms.iter().any(|a|a.iter().all(|p|skips(*p,&empty))){empty.insert(c);}
        }
    }
    for &c in &order {
        if let Err(e)=dfs(&g,&empty,String::new(),c){return e}
    }
    match parse(&g,order[0],text,0){
        Ok((end,tree)) if end==text.len()=>tree,
        Ok((end,_))=>format!("err {end} end"),
        Err((at,set))=>format!("err {at} {}",set.into_iter().collect::<Vec<_>>().join("|")),
    }
}
