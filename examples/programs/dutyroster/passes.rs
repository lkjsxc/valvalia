// Scoped Rust threads may finish in any order. The same owner consumes
// the individual slots after the scope returns.
use crate::clock::Zone;
use crate::protocol::{Decision, Request};
use crate::series::Series;
use crate::worker::Worker;

fn run(workers: &mut [Worker], parallel: bool, visit: impl Fn(&mut Worker) + Sync) {
    if !parallel {
        workers.iter_mut().for_each(visit);
        return;
    }
    std::thread::scope(|scope| {
        for worker in workers {
            scope.spawn(|| visit(worker));
        }
    });
}

pub fn prepare(
    workers: &mut [Worker],
    request: &Request,
    series: &[Series],
    zones: &[Zone],
    parallel: bool,
) {
    run(workers, parallel, |w| w.propose(request, series, zones));
}

pub fn decide(workers: &mut [Worker], decision: Decision, parallel: bool) {
    run(workers, parallel, |w| w.decide(decision));
}

pub fn read(workers: &mut [Worker], id: usize, parallel: bool) {
    run(workers, parallel, |w| w.read(id));
}
