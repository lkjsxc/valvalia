// Standalone comparison for well-formed commands, using only the Rust library.
use std::io::{self, BufRead};

fn decode(s: &str) -> Vec<u8> {
    if s == "-" {
        return vec![];
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
        .collect()
}

fn hex(bytes: &[u8]) -> String {
    if bytes.is_empty() {
        return "-".into();
    }
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn pack(cols: usize, width: usize, mut data: Vec<u8>) {
    let len = data.len();
    let rows = len.div_ceil(cols * width);
    data.resize(rows * cols * width, 0);
    println!("G {rows} {cols} {width} {len}");
    let mut file = vec![];
    for (i, block) in data.chunks_exact(width).enumerate() {
        let word = hex(block);
        println!("D {} {} {word}", i / cols, i % cols);
        file.extend(decode(&word));
    }
    file.truncate(len);
    assert_eq!(file, data[..len]);
    for (kind, count) in [('R', rows), ('C', cols)] {
        for line in 0..count {
            let blocks = data.chunks_exact(width).enumerate().filter(|(i, _)| {
                if kind == 'R' {
                    i / cols == line
                } else {
                    i % cols == line
                }
            });
            let mut sum = vec![0; width];
            for (_, block) in blocks {
                for (byte, add) in sum.iter_mut().zip(block) {
                    *byte ^= add;
                }
            }
            println!("{kind} {line} {}", hex(&sum));
        }
    }
    println!(".");
}

struct Frame {
    rows: usize,
    cols: usize,
    width: usize,
    length: usize,
    cells: Vec<Option<Vec<u8>>>,
    checks: Vec<Vec<u8>>,
}

fn num(s: &str) -> usize {
    s.parse().unwrap()
}

impl Frame {
    fn new(header: &[&str]) -> Self {
        let (rows, cols, width, length) = (
            num(header[1]),
            num(header[2]),
            num(header[3]),
            num(header[4]),
        );
        Self {
            rows,
            cols,
            width,
            length,
            cells: vec![None; rows * cols],
            checks: vec![vec![]; rows + cols],
        }
    }

    fn read(&mut self, record: &str) {
        let w: Vec<_> = record.split_whitespace().collect();
        match w[0] {
            "R" => self.checks[num(w[1])] = decode(w[2]),
            "C" => self.checks[self.rows + num(w[1])] = decode(w[2]),
            "D" => {
                if w[3] != "?" {
                    self.cells[num(w[1]) * self.cols + num(w[2])] = Some(decode(w[3]));
                }
            }
            _ => panic!(),
        }
    }

    fn scan(&self, id: usize) -> (Vec<usize>, Vec<u8>) {
        let (begin, stride, size) = if id < self.rows {
            (id * self.cols, 1, self.cols)
        } else {
            (id - self.rows, self.cols, self.rows)
        };
        let mut unknown = vec![];
        let mut value = self.checks[id].clone();
        for j in 0..size {
            let pos = begin + j * stride;
            if let Some(data) = &self.cells[pos] {
                for (byte, add) in value.iter_mut().zip(data) {
                    *byte ^= add;
                }
            } else {
                unknown.push(pos);
            }
        }
        (unknown, value)
    }

    fn label(&self, line: usize) -> String {
        if line < self.rows {
            format!("R {line}")
        } else {
            format!("C {}", line - self.rows)
        }
    }

    fn resolve(&mut self, trace: bool) {
        for round in 1..=self.cells.len() + 1 {
            if trace {
                println!("round {round}");
            }
            let mut errors = vec![];
            let mut groups = std::collections::BTreeMap::<usize, Vec<Vec<u8>>>::new();
            for id in 0..self.checks.len() {
                let (missing, value) = self.scan(id);
                if missing.is_empty() && value.iter().any(|&b| b != 0) {
                    errors.push(id);
                }
                if let [pos] = missing.as_slice() {
                    if trace {
                        println!(
                            "offer {} {} {} {}",
                            self.label(id),
                            pos / self.cols,
                            pos % self.cols,
                            hex(&value)
                        );
                    }
                    groups.entry(*pos).or_default().push(value);
                }
            }
            if let Some(&bad) = errors.first() {
                println!("bad {}", self.label(bad));
                return;
            }
            if groups.is_empty() {
                let mut unknown = String::new();
                for (i, cell) in self.cells.iter().enumerate() {
                    if cell.is_none() {
                        unknown += &format!(" {} {}", i / self.cols, i % self.cols);
                    }
                }
                if unknown.is_empty() {
                    let mut data: Vec<u8> =
                        self.cells.iter().flatten().flatten().copied().collect();
                    data.truncate(self.length);
                    println!("file {}", hex(&data));
                } else {
                    println!("missing{unknown}");
                }
                return;
            }
            for (&i, values) in &groups {
                if values.iter().any(|v| v != &values[0]) {
                    println!("conflict {} {}", i / self.cols, i % self.cols);
                    return;
                }
                if values[0]
                    .iter()
                    .skip(self.length.saturating_sub(i * self.width))
                    .any(|&b| b != 0)
                {
                    println!("padding {} {}", i / self.cols, i % self.cols);
                    return;
                }
            }
            for (i, mut values) in groups {
                let value = values.pop().unwrap();
                if trace {
                    println!("put {} {} {}", i / self.cols, i % self.cols, hex(&value));
                }
                self.cells[i] = Some(value);
            }
        }
        unreachable!();
    }
}

fn main() {
    let mut lines = io::stdin().lock().lines().map(Result::unwrap);
    while let Some(line) = lines.next() {
        let words: Vec<_> = line.split_whitespace().collect();
        if words[0] == "P" {
            pack(num(words[1]), num(words[2]), decode(words[3]));
        } else {
            let mut frame = Frame::new(&words);
            for record in lines.by_ref().take_while(|l| l != ".") {
                frame.read(&record);
            }
            frame.resolve(words.get(5) == Some(&"trace"));
        }
    }
}
