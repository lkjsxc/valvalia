// Scoped Rust threads may finish in any order. The same owner consumes
// the individual slots after the scope returns.
use crate::clock::Zone;
use crate::protocol::{Decision, Request};
use crate::series::Series;
use crate::worker::Worker;

fn run(workers: &mut [Worker], visit: impl Fn(&mut Worker) + Sync) {
    std::thread::scope(|scope| {
        for worker in workers {
            scope.spawn(|| visit(worker));
        }
    });
}

pub fn prepare(workers: &mut [Worker], request: &Request, series: &[Series], zones: &[Zone]) {
    run(workers, |w| w.propose(request, series, zones));
}

pub fn decide(workers: &mut [Worker], decision: Decision) {
    run(workers, |w| w.decide(decision));
}

pub fn read(workers: &mut [Worker], id: usize) {
    run(workers, |w| w.read(id));
}
