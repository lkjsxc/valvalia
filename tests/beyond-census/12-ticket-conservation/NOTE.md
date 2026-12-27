# Conservation of linear values in containers

Closest Rust: `Vec<Job>` with a `#[must_use]` Job. `truncate`, `clear` or simply letting the
Vec go out of scope drops pending jobs; Rust cannot state that every element leaves through
`serve`. The valvalia checker admits transfers through `push` and `pop`. The
drain loop observes `None` from the exact queue before dropping it. Abandoning
the queue leaves a live obligation on the vector. Checking the length is legal.
When `truncate` removes the first unwanted job, it discards the `Option<Job>`
returned by `pop`. The checker rejects that drop because the job is still live.
