// Recompute summary inputs using the Rust parser's own lexical tables.
use crate::Tree;
use std::collections::BTreeMap;

#[derive(Clone)]
pub struct Summary {
    pub start: usize,
    pub len: usize,
    pub byte: usize,
    source: String,
    name: String,
    nested: usize,
    sites: usize,
    deps: BTreeMap<String, usize>,
    rows: Vec<(usize, usize, Vec<usize>)>,
}

impl Summary {
    fn bytes(&self) -> usize {
        24 + self.source.len()
            + self.deps.keys().map(|k| 16 + k.len()).sum::<usize>()
            + self.rows.iter().map(|r| 24 + 8 * r.2.len()).sum::<usize>()
    }
    fn local(tree: &Tree, name: &str) -> usize {
        tree.scopes[0]
            .bindings
            .iter()
            .find(|&&i| tree.t[i].w == name)
            .map_or(0, |i| i + 1)
    }
    fn changed(&self, tree: &Tree, body: &str) -> bool {
        self.source != body || self.deps.iter().any(|(k, &v)| Self::local(tree, k) != v)
    }
    fn build(tree: &Tree, source: &str, start: usize, end: usize) -> Self {
        let mut result = Self {
            start,
            len: end - start,
            byte: tree.t[start].start,
            source: source.to_string(),
            name: tree.t[start + 1].w.clone(),
            nested: 1,
            sites: 0,
            deps: BTreeMap::new(),
            rows: vec![],
        };
        for i in start + 2..end {
            let tok = &tree.t[i];
            if tok.w == "def" {
                result.nested += 1
            }
            if !tok.name() {
                continue;
            }
            let mut scope = tree.at[i];
            if tree.scopes[scope].bindings.contains(&i) {
                result.sites += 1;
            }
            let mut route = vec![];
            let binding = loop {
                let block = &tree.scopes[scope];
                if scope == 0 {
                    route.push(0);
                    let global = Self::local(tree, &tok.w);
                    result.deps.insert(tok.w.clone(), global);
                    break global;
                }
                route.push(block.id - start);
                if let Some(&b) = block.bindings.iter().find(|&&b| tree.t[b].w == tok.w) {
                    break b + 1 - start;
                }
                scope = block.parent;
            };
            result.rows.push((i - start, binding, route));
        }
        result
    }
}

#[derive(Default)]
pub struct Cache {
    pub items: Vec<Summary>,
    pub hits: usize,
    pub retained: usize,
    pub rebased: usize,
    pub bytes: usize,
}
impl Cache {
    pub fn build(tree: &Tree, text: &str, old: &[Summary]) -> Self {
        let mut result = Cache::default();
        for (n, &start) in tree.top.iter().enumerate() {
            if tree.t[start].w != "def" {
                continue;
            }
            let end = tree.top.get(n + 1).copied().unwrap_or(tree.t.len());
            let byte = tree.t[start].start;
            let body = &text[byte..tree.t[end - 1].end];
            let item = if let Some(prev) = old
                .get(result.items.len())
                .filter(|p| !p.changed(tree, body))
            {
                result.hits += 1;
                result.retained += prev.nested;
                if prev.start != start || prev.byte != byte {
                    result.rebased += prev.len;
                }
                Summary {
                    start,
                    byte,
                    ..prev.clone()
                }
            } else {
                Summary::build(tree, body, start, end)
            };
            result.bytes += item.bytes();
            result.items.push(item);
        }
        result
    }
    pub fn audit(&self, tree: &Tree) -> String {
        let mut count = 0;
        let mut sites = 0;
        for f in &self.items {
            count += f.nested;
            sites += f.sites;
            for (rel, b, path) in &f.rows {
                let delta = if path.last() == Some(&0) { 0 } else { f.start };
                let route = path
                    .iter()
                    .map(|p| {
                        if *p == 0 {
                            "0".into()
                        } else {
                            (p + f.start).to_string()
                        }
                    })
                    .collect::<Vec<_>>()
                    .join("/");
                assert_eq!(tree.address(f.start + rel), (b + delta, route));
            }
        }
        let middle = self
            .items
            .get(self.items.len() / 2)
            .map_or("-", |s| s.name.as_str());
        format!(
            "index {count} {sites} {middle} {}\ncache {} {} {} {}\n",
            self.retained,
            self.items.len() - self.hits,
            self.hits,
            self.rebased,
            self.bytes
        )
    }
}

impl Cache {
    fn materialize(&self, tree: &Tree) -> Vec<(usize, Vec<usize>)> {
        let mut rows = vec![(0, vec![]); tree.t.len()];
        for (i, t) in tree.t.iter().enumerate() {
            if t.name() && tree.at[i] == 0 {
                rows[i] = (Summary::local(tree, &t.w), vec![0]);
            }
        }
        for f in &self.items {
            for (rel, b, path) in &f.rows {
                let delta = if path.last() == Some(&0) { 0 } else { f.start };
                let route = path
                    .iter()
                    .map(|p| if *p == 0 { 0 } else { p + f.start })
                    .collect();
                rows[f.start + rel] = (b + delta, route);
            }
        }
        rows
    }
}

pub fn speed(rounds: usize, paths: &[String]) {
    for pair in paths.chunks_exact(2) {
        let texts = pair
            .iter()
            .map(|p| std::fs::read_to_string(p).unwrap())
            .collect::<Vec<_>>();
        let trees = texts
            .iter()
            .map(|s| Tree::parse(crate::lex(s).unwrap()).unwrap())
            .collect::<Vec<_>>();
        let mut base = Cache::build(&trees[0], &texts[0], &[]);
        for i in [1, 0] {
            base = Cache::build(&trees[i], &texts[i], &base.items);
            let rows = base.materialize(&trees[i]);
            for (n, t) in trees[i].t.iter().enumerate() {
                if t.name() {
                    let (id, path) = trees[i].address(n);
                    assert_eq!(rows[n].0, id);
                    assert_eq!(
                        rows[n]
                            .1
                            .iter()
                            .map(|p| p.to_string())
                            .collect::<Vec<_>>()
                            .join("/"),
                        path
                    );
                    print!("{}", trees[i].row(n));
                }
            }
        }
        for mode in ["cold", "reuse"] {
            let (mut visits, mut hits, mut rebased, mut bytes) = (0, 0, 0, 0);
            let mut current = Cache::build(&trees[0], &texts[0], &[]);
            let begin = std::time::Instant::now();
            for r in 0..rounds {
                let i = (r + 1) % 2;
                current = Cache::build(
                    &trees[i],
                    &texts[i],
                    if mode == "cold" { &[] } else { &current.items },
                );
                std::hint::black_box(current.materialize(&trees[i]));
                visits += current.items.len() - current.hits;
                hits += current.hits;
                rebased += current.rebased;
                bytes += current.bytes;
            }
            let ns = begin.elapsed().as_nanos();
            println!("{mode} {visits} {hits} {rebased} {bytes} {ns}");
        }
    }
}
