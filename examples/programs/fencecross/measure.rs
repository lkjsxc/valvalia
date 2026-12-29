use super::geometry::{self, Time};
use super::{Point, Route, Yard};
use std::cell::Cell;
use std::time::Instant;

thread_local! {
    pub static COMPARISONS: Cell<usize> = const {Cell::new(0)};
    pub static CANDIDATES: Cell<usize> = const {Cell::new(0)};
    pub static OPEN: Cell<usize> = const {Cell::new(0)};
}

pub fn timed(route: &Route) -> String {
    COMPARISONS.set(0);
    CANDIDATES.set(0);
    OPEN.set(0);
    let start = Instant::now();
    let report = super::trace::trace(route, &route.points);
    let ns = start.elapsed().as_nanos();
    format!(
        "{ns} {0} {0} {1} {2} {report}",
        CANDIDATES.get(),
        COMPARISONS.get(),
        OPEN.get()
    )
}

// A different index for the comparison program. Search the left edges
// in each zone, then retain all rectangles meeting the link's box.
pub struct ByLeft {
    order: Vec<(bool, [i64; 4])>,
    indexed: bool,
}

impl ByLeft {
    pub fn new(y: &Yard, indexed: bool) -> Self {
        let mut order = y.bounds.clone();
        if indexed {
            order.sort_by_key(|(_, r)| r[0]);
        }
        Self { order, indexed }
    }

    pub fn spans(&self, a: Point, b: Point) -> Vec<(Time, Time)> {
        let mut tmp = Yard {
            name: String::new(),
            bounds: vec![],
        };
        if self.indexed {
            let stop = self.order.partition_point(|(_, r)| r[0] <= a[1].max(b[1]));
            tmp.bounds
                .extend(self.order[..stop].iter().copied().filter(|(_, r)| {
                    r[2] >= a[1].min(b[1]) && r[1] <= a[2].max(b[2]) && r[3] >= a[2].min(b[2])
                }));
        } else {
            tmp.bounds.clone_from(&self.order);
        }
        CANDIDATES.set(CANDIDATES.get() + tmp.bounds.len());
        let spans = geometry::spans(&tmp, a, b);
        if spans.last().is_some_and(|s| s.1 == geometry::tick(b[0])) {
            OPEN.set(OPEN.get() + 1);
        }
        spans
    }
}
