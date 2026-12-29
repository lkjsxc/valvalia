use crate::{error, Answer, Tok};
#[derive(Clone, Default)]
pub struct Scope {
    pub parent: usize,
    pub id: usize,
    pub bindings: Vec<usize>,
}
#[derive(Clone)]
pub struct Tree {
    pub t: Vec<Tok>,
    pub scopes: Vec<Scope>,
    pub at: Vec<usize>,
    pub top: Vec<usize>,
}
impl Tok {
    pub fn name(&self) -> bool {
        self.w.as_bytes()[0].is_ascii_lowercase() && self.w != "def" && self.w != "return"
    }
    fn issue(&self, what: &str) -> String {
        error(what, self.row, self.col)
    }
}
struct Line<'a> {
    words: &'a [Tok],
    i: usize,
}
impl Line<'_> {
    fn fail(&self, reason: &str) -> String {
        if let Some(t) = self.words.get(self.i) {
            return t.issue(reason);
        }
        let t = self.words.last().unwrap();
        error(reason, t.row, t.col + t.w.len())
    }
    fn accept(&mut self, s: &str) -> bool {
        let ok = self.words.get(self.i).is_some_and(|t| t.w == s);
        self.i += ok as usize;
        ok
    }
    fn want(&mut self, s: &str) -> Answer<()> {
        self.accept(s)
            .then_some(())
            .ok_or_else(|| self.fail("syntax"))
    }
    fn id(&mut self) -> Answer<usize> {
        let pos = self.i;
        if !self.words.get(pos).is_some_and(Tok::name) {
            return Err(self.fail("syntax"));
        }
        self.i += 1;
        Ok(pos)
    }
    fn expr(&mut self, level: usize) -> Answer<()> {
        if level > 16 {
            return Err(self.fail("expression"));
        }
        loop {
            if self.accept("(") {
                self.expr(level + 1)?;
                self.want(")")?;
            } else if self
                .words
                .get(self.i)
                .is_some_and(|t| t.w.as_bytes()[0].is_ascii_digit())
            {
                self.i += 1;
            } else {
                self.id()?;
                if self.accept("(") && !self.accept(")") {
                    self.expr(level + 1)?;
                    while self.accept(",") {
                        self.expr(level + 1)?;
                    }
                    self.want(")")?;
                }
            }
            if !self.accept("+") {
                return Ok(());
            }
        }
    }
}
impl Tree {
    pub fn parse(t: Vec<Tok>) -> Answer<Self> {
        let mut tree = Self {
            at: vec![0; t.len()],
            scopes: vec![Scope::default()],
            t,
            top: vec![],
        };
        tree.body(0, 0, 0)?;
        Ok(tree)
    }
    fn body(&mut self, scope: usize, depth: usize, mut pos: usize) -> Answer<usize> {
        while pos < self.t.len() {
            let first = &self.t[pos];
            if first.level < depth {
                break;
            }
            if first.level > depth {
                return Err(first.issue("indent"));
            }
            if depth == 0 {
                self.top.push(pos)
            }
            let end = pos + self.t[pos..].partition_point(|w| w.row == first.row);
            self.at[pos..end].fill(scope);
            let mut l = Line {
                words: &self.t[pos..end],
                i: 0,
            };
            let definition = l.accept("def");
            if definition {
                let id = pos + l.id()?;
                self.scopes[scope].bindings.push(id);
                let mut child = Scope {
                    parent: scope,
                    id: id + 1,
                    bindings: vec![],
                };
                l.want("(")?;
                if !l.accept(")") {
                    loop {
                        let arg = pos + l.id()?;
                        if child
                            .bindings
                            .iter()
                            .any(|&old| self.t[old].w == self.t[arg].w)
                        {
                            return Err(self.t[arg].issue("duplicate"));
                        }
                        child.bindings.push(arg);
                        self.at[arg] = self.scopes.len();
                        if !l.accept(",") {
                            break;
                        }
                    }
                    l.want(")")?;
                }
                l.want(":")?;
                self.scopes.push(child);
            } else {
                if l.accept("return") {
                    if depth == 0 {
                        return Err(first.issue("return"));
                    }
                } else {
                    self.scopes[scope].bindings.push(pos + l.id()?);
                    l.want("=")?;
                }
                l.expr(0)?;
            }
            if l.i != l.words.len() {
                return Err(l.fail("syntax"));
            }
            pos = end;
            if definition {
                if pos == self.t.len() || self.t[pos].level <= depth {
                    return Err(self.t[pos.min(self.t.len() - 1)].issue("body"));
                }
                pos = self.body(self.scopes.len() - 1, depth + 1, pos)?;
            }
        }
        Ok(pos)
    }
}
impl Tree {
    pub fn address(&self, i: usize) -> (usize, String) {
        let mut p = self.at[i];
        let mut path = vec![];
        loop {
            let scope = &self.scopes[p];
            path.push(scope.id.to_string());
            if let Some(&b) = scope.bindings.iter().find(|&&j| self.t[j].w == self.t[i].w) {
                return (b + 1, path.join("/"));
            }
            if p == 0 {
                return (0, path.join("/"));
            }
            p = scope.parent;
        }
    }
    pub fn identity(&self, i: usize) -> String {
        let id = self.address(i).0;
        if id == 0 {
            format!("?{}", self.t[i].w)
        } else {
            id.to_string()
        }
    }
    pub fn row(&self, i: usize) -> String {
        let t = &self.t[i];
        let role = if self.scopes[self.at[i]].bindings.contains(&i) {
            "bind"
        } else {
            "read"
        };
        format!(
            "name {} {} {} {} {} {} {} {}\n",
            i + 1,
            t.row,
            t.col,
            role,
            t.w,
            self.identity(i),
            self.address(i).1,
            t.start
        )
    }
}
impl Tree {
    pub fn select(&self, s: &str) -> Option<usize> {
        if !s.bytes().all(|c| c.is_ascii_digit()) {
            return None;
        }
        let off = s.parse::<usize>().ok()?;
        self.t
            .iter()
            .position(|t| t.name() && t.start <= off && off < t.end)
    }
}
