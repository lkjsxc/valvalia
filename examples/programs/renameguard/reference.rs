mod cache;
use cache::Cache;
mod parser;
mod preview;
use parser::Tree;
// Independent comparison for the fixture driver. Run on trusted fixture paths.
use std::{env, fmt::Write, fs};
type Answer<T> = Result<T, String>;
#[derive(Clone)]
struct Tok {
    start: usize,
    end: usize,
    row: usize,
    col: usize,
    level: usize,
    w: String,
}
fn error(what: &str, row: usize, col: usize) -> String {
    format!("error {what} {row} {col}\n")
}
const RESERVED:&str="and as assert async await break class continue del elif else except finally for from global if import in is lambda nonlocal not or pass raise try while with yield";
fn lex(src: &str) -> Answer<Vec<Tok>> {
    if src.len() > 8192 {
        return Err("error size\n".into());
    }
    let mut out = vec![];
    let mut offset = 0;
    for (n, raw) in src.split('\n').enumerate() {
        let row = n + 1;
        if let Some(i) = raw.bytes().position(|c| !(32..=126).contains(&c)) {
            return Err(error("character", row, i + 1));
        }
        let code = raw.split('#').next().unwrap();
        let indent = code.len() - code.trim_start().len();
        let mut rest = code.trim_start();
        if !rest.is_empty() {
            if indent % 4 != 0 {
                return Err(error("indent", row, indent + 1));
            }
            if indent > 64 {
                return Err(error("depth", row, indent + 1));
            }
        }
        while !rest.is_empty() {
            let i = code.len() - rest.len();
            let err = |s| error(s, row, i + 1);
            if out.len() == 1024 {
                return Err(err("tokens"));
            }
            let len = match rest.as_bytes()[0] {
                b'a'..=b'z' => rest
                    .bytes()
                    .take_while(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == 95)
                    .count(),
                b'0'..=b'9' => rest.bytes().take_while(u8::is_ascii_digit).count(),
                b'(' | b')' | b',' | b'+' | b':' | b'=' => 1,
                _ => return Err(err("character")),
            };
            let w = &rest[..len];
            if w.starts_with('0') && len > 1 {
                return Err(err("zero"));
            }
            if RESERVED.split_whitespace().any(|kw| kw == w) {
                return Err(err("keyword"));
            }
            out.push(Tok {
                start: offset + i,
                end: offset + i + len,
                row,
                col: i + 1,
                level: indent / 4,
                w: w.into(),
            });
            rest = rest[len..].trim_start();
        }
        offset += raw.len() + 1;
    }
    Ok(out)
}
fn session(mut text: String, script: &str) -> Answer<String> {
    if script.len() > 16384 {
        return Err("error size\n".into());
    }
    let mut tree = Tree::parse(lex(&text)?)?;
    let mut cache = Cache::build(&tree, &text, &[]);
    let (mut doc, mut rev, mut req) = (1usize, 0usize, 0usize);
    let mut history = Vec::new();
    let mut pending: Option<(String, String, String)> = None;
    let mut out = String::new();
    for (n, cmd) in script.lines().filter(|s| !s.is_empty()).enumerate() {
        if n == 128 {
            return Err("error commands\n".into());
        }
        let tokens = &tree.t;
        match cmd {
            _ if cmd.starts_with("preview ") => {
                req += 1;
                pending = None;
                let tag = format!("{doc} {rev} {req}");
                writeln!(out, "request {tag}").unwrap();
                match preview::preview(&tree, &text, &cmd[8..]) {
                    Ok((s, new)) => {
                        out.push_str(&s);
                        pending = Some((tag, text.clone(), new));
                    }
                    Err(s) => out.push_str(&s),
                }
            }
            _ if cmd.starts_with("replace ") => match preview::replace(&tree, &text, &cmd[8..]) {
                Ok(next) => {
                    history.push(text);
                    text = next;
                    tree = Tree::parse(lex(&text)?)?;
                    cache = Cache::build(&tree, &text, &cache.items);
                    pending = None;
                    rev += 1;
                    writeln!(out, "state {doc} {rev}").unwrap();
                }
                Err(s) => out.push_str(&s),
            },
            _ if cmd.starts_with("apply ") => {
                if pending
                    .as_ref()
                    .is_some_and(|(tag, src, _)| tag == &cmd[6..] && *src == text)
                {
                    history.push(text);
                    text = pending.take().unwrap().2;
                    tree = Tree::parse(lex(&text)?)?;
                    cache = Cache::build(&tree, &text, &cache.items);
                    rev += 1;
                    writeln!(out, "state {doc} {rev}").unwrap();
                } else {
                    out.push_str("error stale\n");
                }
            }
            "undo" => {
                if let Some(before) = history.pop() {
                    text = before;
                    tree = Tree::parse(lex(&text)?)?;
                    cache = Cache::build(&tree, &text, &cache.items);
                    pending = None;
                    rev += 1;
                    writeln!(out, "state {doc} {rev}").unwrap();
                } else {
                    out.push_str("error history\n");
                }
            }
            "reopen" => {
                pending = None;
                history.clear();
                doc += 1;
                rev = 0;
                writeln!(out, "state {doc} {rev}").unwrap();
            }
            "audit" => out.push_str(&cache.audit(&tree)),
            "state" => writeln!(out, "state {doc} {rev}").unwrap(),
            _ if cmd.starts_with("inspect ") => match tree.select(&cmd[8..]) {
                Some(i) => {
                    let id = tree.identity(i);
                    writeln!(out, "selected {} {} {}", i + 1, tokens[i].w, id).unwrap();
                    for (j, t) in tokens.iter().enumerate() {
                        if t.name() && tree.identity(j) == id {
                            out.push_str(&tree.row(j));
                        }
                    }
                }
                None => out.push_str("error selector\n"),
            },
            "names" => {
                for (i, t) in tokens.iter().enumerate() {
                    if t.name() {
                        out.push_str(&tree.row(i));
                    }
                }
            }
            "tokens" => {
                for (i, t) in tokens.iter().enumerate() {
                    writeln!(
                        out,
                        "token {} {} {} {} {} {} {}",
                        i + 1,
                        t.start,
                        t.end,
                        t.row,
                        t.col,
                        t.level,
                        t.w
                    )
                    .unwrap();
                }
            }
            "export" => writeln!(out, "bytes {}\n{}", text.len(), text).unwrap(),
            _ => out.push_str("error command\n"),
        }
        if out.len() > 1048576 {
            return Err("error output\n".into());
        }
    }
    Ok(out)
}
fn main() {
    let paths = env::args().skip(1).collect::<Vec<_>>();
    if paths.first().is_some_and(|p| p == "--bench") {
        cache::speed(paths[1].parse().unwrap(), &paths[2..]);
        return;
    }
    for pair in paths.chunks_exact(2) {
        let src = fs::read_to_string(&pair[0]).unwrap();
        let script = fs::read_to_string(&pair[1]).unwrap();
        println!("{}end", session(src, &script).unwrap_or_else(|e| e));
    }
}
