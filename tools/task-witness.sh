#!/bin/sh
# Run the same task bodies under Rust's scoped threads and mpsc. The adapter
# has no linear obligation. The negative cases belong to valvalia's own gate.
set -eu
cd "$(dirname "$0")/.."
mkdir -p target
work=$(mktemp -d target/task-witness.XXXXXX)
count=0
finish() {
    status=$?
    rm -rf -- "$work"
    if [ "$status" = 0 ] && [ "$count" = 28 ]; then
        echo "task witness complete ($count/28)"
    else
        echo "task witness failed ($count/28, exit $status)" >&2
        exit 1
    fi
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
cat > "$work/twins.rs" <<'RS'
mod task {
    use std::sync::mpsc;

    pub struct Sender<T> { index: usize, tx: mpsc::Sender<(usize, T)> }
    impl<T> Sender<T> {
        pub fn send(&mut self, value: T) { self.tx.send((self.index, value)).unwrap(); }
    }

    pub fn phase<I: Send, T: Send>(
        inputs: Vec<I>, produce: impl Fn(I, &mut Sender<T>) + Sync,
    ) -> Vec<T> {
        let (tx, rx) = mpsc::channel();
        let mut lanes: Vec<Vec<T>> = (0..inputs.len()).map(|_| Vec::new()).collect();
        std::thread::scope(|scope| {
            let produce = &produce;
            for (index, input) in inputs.into_iter().enumerate() {
                let mut sender = Sender { index, tx: tx.clone() };
                scope.spawn(move || produce(input, &mut sender));
            }
        });
        drop(tx);
        // mpsc preserves each writer's sends. Restore input order across writers.
        for (index, value) in rx { lanes[index].push(value); }
        lanes.into_iter().flatten().collect()
    }

    // Disconnect by dropping the sender. The receiver can still drain the queue.
    pub struct Inbox<T> {
        tx: Option<mpsc::SyncSender<T>>,
        rx: mpsc::Receiver<T>,
    }
    pub enum TrySend<T> { Sent, Full(T), Closed(T) }
    pub enum Poll<T> { Item(T), Empty, Closed }

    impl<T> Inbox<T> {
        pub fn new(capacity: usize) -> Self {
            assert!(capacity > 0);
            let (tx, rx) = mpsc::sync_channel(capacity);
            Self { tx: Some(tx), rx }
        }
        pub fn try_send(&mut self, message: T) -> TrySend<T> {
            let Some(tx) = &self.tx else { return TrySend::Closed(message) };
            match tx.try_send(message) {
                Ok(()) => TrySend::Sent,
                Err(mpsc::TrySendError::Full(x)) => TrySend::Full(x),
                Err(mpsc::TrySendError::Disconnected(x)) => TrySend::Closed(x),
            }
        }
        pub fn poll(&mut self) -> Poll<T> {
            match self.rx.try_recv() {
                Ok(x) => Poll::Item(x),
                Err(mpsc::TryRecvError::Empty) => Poll::Empty,
                Err(mpsc::TryRecvError::Disconnected) => Poll::Closed,
            }
        }
        pub fn finish(&mut self) { self.tx = None; }
        pub fn cancel(&mut self) {
            self.finish();
            for message in self.rx.try_iter() { drop(message); }
        }
    }

    pub struct Pool<S> {
        states: Vec<S>,
        owner: std::sync::Arc<()>,
        version: usize,
    }

    pub struct Replies<T> {
        owner: std::sync::Arc<()>,
        version: usize,
        values: Vec<T>,
    }

    impl<S: Send> Pool<S> {
        pub fn new(states: Vec<S>) -> Self {
            Self { states, owner: std::sync::Arc::new(()), version: 0 }
        }

        pub fn round(mut self, visit: impl Fn(usize, &mut S) + Sync) -> Self {
            self.version += 1;
            std::thread::scope(|scope| {
                let visit = &visit;
                for (i, state) in self.states.iter_mut().enumerate() {
                    scope.spawn(move || visit(i, state));
                }
            });
            self
        }

        pub fn request<T: Send>(mut self, work: impl Fn(usize, &mut S, usize) -> T + Sync)
            -> (Self, Replies<T>) {
            self.version += 1;
            let version = self.version;
            let values = std::thread::scope(|scope| {
                let work = &work;
                let jobs: Vec<_> = self.states.iter_mut().enumerate()
                    .map(|(i, state)| scope.spawn(move || work(i, state, version))).collect();
                jobs.into_iter().map(|job| job.join().unwrap()).collect()
            });
            let owner = self.owner.clone();
            (self, Replies { owner, version, values })
        }

        pub fn accept<T>(self, replies: Replies<T>) -> (Self, Option<Vec<T>>) {
            let fresh = std::sync::Arc::ptr_eq(&self.owner, &replies.owner)
                && self.version == replies.version;
            (self, fresh.then_some(replies.values))
        }

        pub fn stream<T: Send>(mut self, next: impl Fn(usize, &mut S) -> Option<T> + Sync,
            mut receive: impl FnMut(usize, T)) -> Self {
            self.version += 1;
            let mut live: Vec<_> = self.states.iter_mut().enumerate().collect();
            while !live.is_empty() {
                std::thread::scope(|scope| {
                    let next = &next;
                    let jobs: Vec<_> = live.drain(..).map(|(i, state)| {
                        scope.spawn(move || (i, next(i, state), state))
                    }).collect();
                    let wave: Vec<_> = jobs.into_iter().map(|j| j.join().unwrap()).collect();
                    for (i, message, state) in wave {
                        if let Some(value) = message {
                            receive(i, value);
                            live.push((i, state));
                        }
                    }
                });
            }
            self
        }

        pub fn shutdown(self) -> Vec<S> { self.states }
    }

    pub fn spawn_many<I: Send, T: Send + 'static, U>(
        jobs: Vec<I>, work: impl Fn(usize, I) -> T + Sync, local: impl FnOnce() -> U,
    ) -> (Join<Vec<T>>, U) {
        std::thread::scope(|scope| {
            let work = &work;
            let handles: Vec<_> = jobs.into_iter().enumerate()
                .map(|(i, input)| scope.spawn(move || work(i, input))).collect();
            let here = local();
            (Join(handles.into_iter().map(|h| h.join().unwrap()).collect()), here)
        })
    }

    pub struct Join<T>(T);
    impl<T> Join<T> {
        pub fn join(self) -> T { self.0 }
    }

    pub fn spawn<T: Send, U, F: FnOnce() -> T + Send, G: FnOnce() -> U>(
        worker: F, local: G,
    ) -> (Join<T>, U) {
        std::thread::scope(|scope| {
            let child = scope.spawn(worker);
            let here = local();
            (Join(child.join().unwrap()), here)
        })
    }

    pub fn update<S: Sync, T: Send, U, F: FnOnce(&S) -> T + Send, G: FnOnce(&S) -> U>(
        state: &mut S, worker: F, local: G, commit: impl FnOnce(&mut S, T, U),
    ) {
        let (first, second) = std::thread::scope(|scope| {
            let snapshot = &*state;
            let child = scope.spawn(move || worker(snapshot));
            let here = local(snapshot);
            (child.join().unwrap(), here)
        });
        commit(state, first, second);
    }

    // Sequential model. Evaluate every job before choosing the first error.
    pub fn try_update_many<S, I, P, E, R>(
        state: &mut S, jobs: Vec<I>, propose: impl Fn(usize, &S, I) -> Result<P, E>,
        commit: impl FnOnce(&mut S, Vec<P>) -> R,
    ) -> Result<R, (usize, E)> {
        let mut replies: Vec<_> = jobs.into_iter().enumerate()
            .map(|(i, job)| propose(i, state, job)).collect();
        if let Some(i) = replies.iter().position(Result::is_err) {
            let error = replies.remove(i).err().unwrap();
            for reply in replies { drop(reply); }
            return Err((i, error));
        }
        let values = replies.into_iter().map(|reply| reply.ok().unwrap()).collect();
        Ok(commit(state, values))
    }
}
RS
cases='owned shared spawn_many many_shared update proposals proposal_batches proposal_borrow proposal_counters
       nested transfer pipeline fanout request_reply merge_seq filtered pool_cache versioned shutdown stream wake_ring'
cases="$cases inbox_one inbox_drain inbox_owned inbox_borrowed inbox_drops inbox_pool inbox_pipes"
for name in $cases; do
    file=tests/conformance/task/$name.vva
    echo "mod $name {"
    sed -e 's/^use std::task\([:;]\)/use super::task\1/' \
        -e 's/^fn main()/pub fn run()/' \
        -e 's/crate::service::run/service::run/' \
        -e 's/^fn main(threads: Threads)/pub fn run()/' "$file"
    echo '}'
done >> "$work/twins.rs"
echo 'fn main() {' >> "$work/twins.rs"
for name in $cases; do
    value=$(sed -n 's|^// expect: value \([0-9][0-9]*\)$|\1|p' "tests/conformance/task/$name.vva")
    test -n "$value"
    echo "assert_eq!($name::run(), $value); println!(\"$name $value\");"
done >> "$work/twins.rs"
echo '}' >> "$work/twins.rs"
"${RUSTC:-rustc}" --edition=2021 "$work/twins.rs" -o "$work/twins"
"$work/twins" > "$work/results"
cat "$work/results"
count=$(wc -l < "$work/results")
