use crate::{lex, Answer, Tree, RESERVED};
use std::{collections::BTreeMap, fmt::Write};

pub fn preview(tree: &Tree, text: &str, args: &str) -> Answer<(String, String)> {
    let mut plan = BTreeMap::new();
    let mut input = args.split_whitespace();
    while let Some(off) = input.next() {
        let to = input.next().ok_or("error command\n")?;
        let index = tree.select(off).ok_or("error selector\n")?;
        let id = tree.address(index).0;
        if id == 0 {
            return Err("error external\n".into());
        }
        if !to.as_bytes()[0].is_ascii_lowercase()
            || !to
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == 95)
            || matches!(to, "return" | "def")
            || RESERVED.split_whitespace().any(|k| k == to)
        {
            return Err("error target\n".into());
        }
        if plan.insert(id, to).is_some() {
            return Err("error repeated\n".into());
        }
    }
    if plan.is_empty() {
        return Err("error command\n".into());
    }
    let mut edits = vec![];
    let mut rows = String::new();
    for (i, t) in tree.t.iter().enumerate().filter(|(_, t)| t.name()) {
        if let Some(&w) = plan.get(&tree.address(i).0) {
            if w != t.w {
                writeln!(rows, "edit {} {} {} {} {}", i + 1, t.start, t.end, t.w, w).unwrap();
                edits.push((t.start..t.end, w));
            }
        }
    }
    let mut new = text.to_owned();
    for (range, to) in edits.iter().rev() {
        new.replace_range(range.clone(), to)
    }
    let after = Tree::parse(lex(&new)?)?;
    assert_eq!(tree.t.len(), after.t.len());
    for (i, t) in tree.t.iter().enumerate().filter(|(_, t)| t.name()) {
        if tree.identity(i) != after.identity(i) {
            return Err(format!(
                "conflict {} {} {} {} {} {} {} {}\n",
                i + 1,
                t.row,
                t.col,
                t.w,
                tree.identity(i),
                tree.address(i).1,
                after.identity(i),
                after.address(i).1
            ));
        }
    }
    Ok((format!("preview {}\n{rows}", edits.len()), new))
}

pub fn replace(tree: &Tree, text: &str, args: &str) -> Answer<String> {
    let (number, raw) = args.split_once(' ').ok_or("error command\n")?;
    let pos = number
        .parse::<usize>()
        .ok()
        .and_then(|i| i.checked_sub(1))
        .ok_or("error statement\n")?;
    let start = *tree.top.get(pos).ok_or("error statement\n")?;
    let last = tree.top.get(pos + 1).copied().unwrap_or(tree.t.len()) - 1;
    let end = tree.t[last].end;
    let limit = text[end..].find('\n').map_or(text.len(), |n| end + n);
    let fragment = raw.replace('|', "\n");
    if Tree::parse(lex(&fragment)?)?.top.len() != 1 {
        return Err("error statement\n".into());
    }
    let mut s = text.to_string();
    s.replace_range(tree.t[start].start..limit, &fragment);
    Tree::parse(lex(&s)?)?;
    Ok(s)
}
