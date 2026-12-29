//! Standalone Rust comparison. Read the same ASCII script from stdin.
use std::io::{self, Read};
use std::fmt::Write;
use std::collections::VecDeque;

type Problem = (usize, &'static str);
type Answer<T> = Result<T, Problem>;

struct Fields<'a> {
    words: std::str::Split<'a, char>,
    column: usize,
}

impl<'a> Fields<'a> {
    fn word(&mut self) -> &'a str {
        let word = self.words.next().unwrap_or("");
        self.column += word.len() + 1;
        word
    }

    fn num(&mut self, low: usize, high: usize) -> Answer<usize> {
        let at = self.column;
        let s = self.word();
        if s.is_empty() { return Err((at, "number")); }
        let mut value = 0;
        for ch in s.chars() {
            value = value * 10 + ch.to_digit(10).ok_or((at, "number"))? as usize;
            if value > high { return Err((at, "range")); }
        }
        if value < low { return Err((at, "range")); }
        Ok(value)
    }

    fn done(&mut self) -> Answer<()> {
        if self.words.next().is_some() { return Err((self.column, "extra")); }
        Ok(())
    }
}

fn hex(bytes: &[u8]) -> String {
    let mut s = String::new();
    for b in bytes { write!(s, "{b:02x}").unwrap(); }
    s
}

#[derive(Default)]
struct Capture {
    w: usize, h: usize, fps: usize, window: usize,
    used: std::collections::HashSet<usize>,
    next: usize,
    frames: VecDeque<(usize, Vec<u8>)>,
}

impl Capture {
    fn line(&mut self, line: &str) -> Answer<()> {
        let mut f = Fields { words: line.split(' '), column: 1 };
        let cmd = f.word();
        if cmd == "video" {
            if self.w > 0 { return Err((1, "open")); }
            let next = Self {
                w: f.num(1,64)?, h: f.num(1,64)?, fps: f.num(1,240)?, window: f.num(1,32)?,
                ..Self::default()
            };
            f.done()?;
            *self = next;
            return Ok(());
        }
        if self.w == 0 { return Err((1, "closed")); }
        match cmd {
            "end" => { f.done()?; self.w = 0; }
            "live" | "flat" => {
                f.done()?;
                let (a, b) = if cmd == "flat" {
                    (&self.frames.make_contiguous()[..], &[][..])
                } else { self.frames.as_slices() };
                for (id, raw) in a.iter().chain(b) { println!("frame {id} {}", hex(raw)); }
            }
            "save" => {
                let name = f.num(1,4095)?;
                let past = f.num(1,self.window)?;
                f.done()?;
                if self.next == 0 { return Err((1,"empty")); }
                if !self.used.insert(name) { return Err((6,"name")); }
                let take = past.min(self.frames.len());
                let frames: VecDeque<_> = self.frames.iter().skip(self.frames.len()-take).cloned().collect();
                println!("clip {name} {} {} {} {} {} {take} 0",
                    self.next-take, self.next-1, self.w, self.h, self.fps);
                for (_, raw) in frames { println!("{}", hex(&raw)); }
            }
            "get" => {
                let id = f.num(0,4095)?;
                f.done()?;
                let (_, raw) = self.frames.iter().find(|(n,_)| *n == id).ok_or((5,"missing"))?;
                println!("frame {id} {}", hex(raw));
            }
            _ => {
                let size = self.w * self.h * 2;
                if line.len() != size { return Err((1 + size.min(line.len()), "length")); }
                if let Some(i) = line.bytes().position(|b| !b.is_ascii_hexdigit()) {
                    return Err((i+1, "digit"));
                }
                let raw = (0..size).step_by(2)
                    .map(|i| u8::from_str_radix(&line[i..i+2], 16).unwrap()).collect();
                if self.next == 4096 { return Err((1,"limit")); }
                if self.frames.len() == self.window { self.frames.pop_front(); }
                self.frames.push_back((self.next, raw));
                self.next += 1;
            }
        }
        Ok(())
    }
}

fn main() {
    let mut bytes = vec![];
    io::stdin().take(131073).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 131072 { println!("error 0 131073 size"); return; }
    let mut capture = Capture::default();
    let mut row = 0;
    for line in bytes.split_inclusive(|b| *b == b'\n') {
        row += 1;
        let line = line.strip_suffix(b"\n").unwrap_or(line);
        if let Some(at) = line.iter().position(|b| !b.is_ascii()) {
            println!("error {row} {} ascii", at+1);
            continue;
        }
        if let Err((col, why)) = capture.line(std::str::from_utf8(line).unwrap()) {
            println!("error {row} {col} {why}");
        }
    }
    if capture.w != 0 { println!("error {} 1 end", row+1); }
}
