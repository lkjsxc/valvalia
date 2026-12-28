// Precedence climbing. Keep semantic faults in the tree until EOF.
struct Item {
    tree: String,
    value: Result<i64, String>,
}
struct Cursor<'a> {
    s: &'a str,
    at: usize,
}
impl Cursor<'_> {
    fn peek(&mut self) -> u8 {
        let bytes = self.s.as_bytes();
        while bytes.get(self.at).is_some_and(|b| b.is_ascii_whitespace()) {
            self.at += 1;
        }
        bytes.get(self.at).copied().unwrap_or(0)
    }
    fn expression(&mut self, min: u8) -> Result<Item, String> {
        let token = self.peek();
        let start = self.at;
        let mut lhs = match token {
            b'(' | b'-' => {
                self.at += 1;
                let mut arg = self.expression(if token == b'(' { 0 } else { 3 })?;
                let mut name = "neg";
                if token == b'(' {
                    if self.peek() != b')' {
                        return Err(format!("err {} )", self.at));
                    }
                    self.at += 1;
                    name = "group";
                } else {
                    arg.value = arg
                        .value
                        .and_then(|x| x.checked_neg().ok_or(format!("fault {start} overflow")));
                }
                Item {
                    tree: format!("{name}@{start}:{}({})", self.at, arg.tree),
                    value: arg.value,
                }
            }
            b'0'..=b'9' => {
                while self
                    .s
                    .as_bytes()
                    .get(self.at)
                    .is_some_and(u8::is_ascii_digit)
                {
                    self.at += 1;
                }
                Item {
                    tree: format!("int-{}@{start}:{}", &self.s[start..self.at], self.at),
                    value: self.s[start..self.at]
                        .parse()
                        .map_err(|_| format!("fault {start} overflow")),
                }
            }
            _ => return Err(format!("err {start} factor")),
        };
        loop {
            let end = self.at;
            let op = self.peek();
            let p = match op {
                b'+' | b'-' => 1,
                b'*' | b'/' => 2,
                _ => 0,
            };
            if p == 0 || p < min {
                self.at = end;
                break;
            }
            let at = self.at;
            self.at += 1;
            let rhs = self.expression(p + 1)?;
            lhs.value = lhs.value.and_then(|x| {
                rhs.value.and_then(|y| {
                    match op {
                        b'+' => x.checked_add(y),
                        b'-' => x.checked_sub(y),
                        b'*' => x.checked_mul(y),
                        _ if y == 0 => return Err(format!("fault {at} zero")),
                        _ => x.checked_div(y),
                    }
                    .ok_or(format!("fault {at} overflow"))
                })
            });
            lhs.tree = format!(
                "{}@{start}:{}({},{})",
                op as char, self.at, lhs.tree, rhs.tree
            );
        }
        Ok(lhs)
    }
}
pub fn answer(s: &str) -> String {
    let mut cursor = Cursor { s, at: 0 };
    match cursor.expression(0) {
        Err(e) => e,
        Ok(_) if cursor.peek() != 0 => format!("err {} end", cursor.at),
        Ok(item) => match item.value {
            Ok(n) => format!("{} = {n}", item.tree),
            Err(e) => e,
        },
    }
}
