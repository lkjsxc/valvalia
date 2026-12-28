use std::collections::BTreeMap;

struct Reader<'a> {
    text: &'a str,
    pos: usize,
    keys: Vec<&'a str>,
}
type Parsed = Result<String, String>;

impl<'a> Reader<'a> {
    fn head(&self) -> Option<char> {
        self.text[self.pos..].chars().next()
    }
    fn skip(&mut self) {
        while matches!(self.head(), Some(' ' | '\n' | '\r' | '\t')) {
            self.pos += 1
        }
    }
    fn error(&self, msg: &str) -> String {
        format!("err {} {msg}", self.pos)
    }
    fn unit(&mut self) -> Result<u16, String> {
        let mut value = 0u16;
        for _ in 0..4 {
            let digit = self
                .head()
                .and_then(|c| c.to_digit(16))
                .ok_or_else(|| self.error("hex"))?;
            self.pos += 1;
            value = value * 16 + digit as u16;
        }
        Ok(value)
    }
    fn unicode(&mut self) -> Result<char, String> {
        self.pos += 1;
        let at = self.pos;
        let first = self.unit()?;
        if let Some(c) = char::from_u32(first as u32) {
            return Ok(c);
        }
        if first >= 0xdc00 {
            return Err(format!("err {at} scalar"));
        }
        if !self.text[self.pos..].starts_with("\\u") {
            return Err(self.error("low-surrogate"));
        }
        self.pos += 2;
        let at = self.pos;
        let low = self.unit()?;
        char::decode_utf16([first, low])
            .next()
            .unwrap()
            .map_err(|_| format!("err {at} low-surrogate"))
    }
    fn string(&mut self) -> Parsed {
        let at = self.pos;
        self.pos += 1;
        let mut decoded = String::new();
        loop {
            match self.head() {
                None => return Err(self.error("quote")),
                Some('"') => {
                    self.pos += 1;
                    break;
                }
                Some('\\') => {
                    self.pos += 1;
                    if self.head() == Some('u') {
                        decoded.push(self.unicode()?);
                        continue;
                    }
                    decoded.push(match self.head() {
                        Some('b') => '\x08',
                        Some('f') => '\x0c',
                        Some('n') => '\n',
                        Some('t') => '\t',
                        Some('r') => '\r',
                        Some(c @ ('"' | '\\' | '/')) => c,
                        _ => return Err(self.error("escape")),
                    });
                    self.pos += 1;
                }
                Some(c) if c < ' ' => return Err(self.error("printable")),
                Some(c) => {
                    decoded.push(c);
                    self.pos += c.len_utf8();
                }
            }
        }
        let hex = decoded
            .bytes()
            .map(|b| format!("{b:02x}"))
            .collect::<String>();
        Ok(format!("str-{hex}@{at}:{}", self.pos))
    }
    fn value(&mut self) -> Parsed {
        self.skip();
        let at = self.pos;
        match self.head() {
            Some('"') => self.string(),
            Some('0'..='9') => {
                while matches!(self.head(), Some('0'..='9')) {
                    self.pos += 1;
                }
                Ok(format!(
                    "num-{}@{at}:{}",
                    &self.text[at..self.pos],
                    self.pos
                ))
            }
            Some('[' | '{') => {
                let table = self.head() == Some('{');
                let (name, end) = if table {
                    ("table", '}')
                } else {
                    ("array", ']')
                };
                self.pos += 1;
                let mut children = vec![];
                let mut seen = BTreeMap::new();
                let mut names = vec![];
                self.skip();
                while self.head() != Some(end) {
                    if !children.is_empty() {
                        if self.head() != Some(',') {
                            return Err(self.error(if table { ",|}" } else { ",|]" }));
                        }
                        self.pos += 1;
                        self.skip();
                    }
                    if table {
                        let start = self.pos;
                        if !matches!(self.head(), Some('a'..='z' | 'A'..='Z' | '_')) {
                            return Err(self.error("key"));
                        }
                        while self
                            .head()
                            .is_some_and(|c| c.is_ascii_alphanumeric() || c == '_')
                        {
                            self.pos += 1;
                        }
                        let key = &self.text[start..self.pos];
                        if let Some(old) = seen.insert(key, start) {
                            return Err(format!("err {start} duplicate {old}"));
                        }
                        names.push(key);
                        let key_end = self.pos;
                        self.skip();
                        if self.head() != Some(':') {
                            return Err(self.error(":"));
                        }
                        self.pos += 1;
                        let value = self.value()?;
                        children.push(format!(
                            "pair@{start}:{}(key@{start}:{key_end},{value})",
                            self.pos
                        ));
                    } else {
                        children.push(self.value()?);
                    }
                    self.skip();
                }
                self.pos += 1;
                self.keys.extend(names);
                let rest = if children.is_empty() {
                    String::new()
                } else {
                    format!("({})", children.join(","))
                };
                Ok(format!("{name}@{at}:{}{rest}", self.pos))
            }
            _ => Err(self.error("value")),
        }
    }
}

pub fn answer(text: &str) -> String {
    let mut reader = Reader {
        text,
        pos: 0,
        keys: vec![],
    };
    match reader.value() {
        Err(e) => e,
        Ok(tree) => {
            reader.skip();
            if reader.head().is_some() {
                return reader.error("end");
            }
            let mut result = format!("{tree} keys");
            for name in reader.keys {
                result.push(' ');
                result.push_str(name);
            }
            result
        }
    }
}
