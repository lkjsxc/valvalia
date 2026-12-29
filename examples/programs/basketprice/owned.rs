#[derive(Clone)]
pub enum Rule<'a> {
    One(std::borrow::Cow<'a, str>, usize, usize),
    Two(std::borrow::Cow<'a, str>, usize, usize, usize),
    Plain,
}

pub fn single(name: &str, item: usize, off: usize) -> Rule<'_> {
    Rule::One(name.to_owned().into(), item, off)
}

pub fn pair(name: &str, a: usize, b: usize, off: usize) -> Rule<'_> {
    Rule::Two(name.to_owned().into(), a, b, off)
}

impl<'a> Rule<'a> {
    pub fn name(&self) -> &str {
        match self {
            Rule::One(n, _, _) => n,
            Rule::Two(n, _, _, _) => n,
            Rule::Plain => "-",
        }
    }

    pub fn saving(&self) -> usize {
        match self {
            Rule::One(_, _, off) => *off,
            Rule::Two(_, _, _, off) => *off,
            Rule::Plain => 0,
        }
    }

    pub fn accepts(&self, item: usize, other: Option<usize>) -> bool {
        match self {
            Rule::One(_, a, _) => item == *a && other.is_none(),
            Rule::Two(_, a, b, _) => {
                (item == *a && other == Some(*b)) ||
                (item == *b && other == Some(*a))
            }
            Rule::Plain => false,
        }
    }
}
