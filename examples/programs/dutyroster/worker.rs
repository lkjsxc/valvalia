// Independent publication strategy for the comparison. Keep a complete
// trial copy and swap it into place only after the matching commit.
use crate::batch::{Problem, Reason};
use crate::clock::Zone;
use crate::coverage::Window;
use crate::edit;
use crate::inventory::{self, Inventory};
use crate::live::Live;
use crate::metrics::Counters;
use crate::protocol::{Ack, Decision, Proposal, Request};
use crate::series::{Duty, Series};

pub struct Worker {
    pub team: usize,
    pub live: Live,
    pub counts: Counters,
    pub acknowledgement: Option<Ack>,
    pub report: Option<Inventory>,
    pub proposal: Option<Proposal>,
    trial: Option<(usize, Live)>,
    last: usize,
}

impl Worker {
    pub fn new(team: usize) -> Self {
        Self {
            team,
            live: Live::empty(),
            counts: Counters::new(false),
            acknowledgement: None,
            report: None,
            proposal: None,
            trial: None,
            last: 0,
        }
    }

    pub fn query(
        &mut self,
        window: Window,
        series: &[Series],
        zones: &[Zone],
        out: &mut Vec<Duty>,
    ) {
        if self.counts.fresh {
            let mut all = vec![];
            for (i, s) in series
                .iter()
                .enumerate()
                .filter(|(_, s)| s.team == self.team)
            {
                self.counts.expanded += s.count;
                self.live.fresh(i, s, zones, &mut all);
            }
            self.counts.examined += all.len();
            out.extend(all.into_iter().filter(|d| window.overlaps(d)));
        } else {
            self.counts.examined += self.live.starts.query(window, out);
        }
    }

    pub fn propose(&mut self, request: &Request, series: &[Series], zones: &[Zone]) {
        assert!(self.idle() && request.id > self.last);
        let mut copy = Live::empty();
        copy.rows.clone_from(&self.live.rows);
        copy.starts.keep_bound(self.live.starts.longest());
        for d in copy.rows.values().filter_map(|r| r.current()) {
            copy.starts.insert(d);
        }
        let mut reply = Proposal::empty(request.id, self.team);
        let mut changed = Vec::new();
        let mut tasks = 0;
        for task in request.tasks.iter().filter(|t| t.team == self.team) {
            tasks += 1;
            let key = task.edit.key;
            if let Some(change) = edit::resolve(task.edit, task.series, series, zones) {
                changed.push(key);
                reply.removed.extend(self.live.rows[&key].current());
                copy.update(key, change);
                reply.added.extend(copy.rows[&key].current());
            } else {
                reply.errors.push(Problem {
                    line: task.line,
                    reason: Reason::Missing,
                });
            }
        }
        self.query(request.window, series, zones, &mut reply.unchanged);
        reply.unchanged.retain(|d| !changed.contains(&d.key));
        self.counts.proposal(tasks, changed.len(), &reply);
        self.trial = Some((request.id, copy));
        self.proposal = Some(reply);
    }

    pub fn decide(&mut self, decision: Decision) {
        let applied = self
            .trial
            .as_ref()
            .is_some_and(|(id, _)| *id == decision.id);
        if applied {
            let (id, next) = self.trial.take().unwrap();
            if decision.commit {
                self.live = next;
            }
            self.last = id;
        }
        self.counts.decision();
        self.acknowledgement = Some(Ack {
            id: decision.id,
            team: self.team,
            commit: decision.commit,
            applied,
        });
    }

    pub fn read(&mut self, id: usize) {
        let report = inventory::capture(id, self.team, &self.live);
        self.counts.inventory(&report);
        self.report = Some(report);
    }

    pub fn idle(&self) -> bool {
        self.trial.is_none()
            && self.proposal.is_none()
            && self.acknowledgement.is_none()
            && self.report.is_none()
    }
}

impl Worker {
    pub fn waiting(&self, id: usize) -> bool {
        self.trial
            .as_ref()
            .is_some_and(|(pending, _)| *pending == id)
            && self.proposal.is_none()
            && self.acknowledgement.is_none()
    }
}
