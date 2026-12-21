/* Two writers at one durable tip. See examples/history/birth.md.
 * Breadth-first search runs to closure and retains a shortest path to each state.
 * The bound is on actors, inputs and log slots, not on the number of faults.
 * A PC inside H or O owns that lock. The other lock can progress independently.
 * A stage is private until rename, so its length and sync are encoded by the PC.
 * Abandoned stages are discarded before use and need no persistent identity. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { BUCKETS = 1 << 15 };
enum { SAME, CONFLICT, RIVALS };
enum { ROOT, A, B, TORN, ABSENT };  /* A/B stand for the whole tuple and tip */
enum { BLOB = 4, REF = 8, CHILD = BLOB | REF }; /* A/B also name the archives */
enum { FIRST, PUT, SECOND, WRITING, DONE };
enum Answer { WRITTEN, RECORDED, COLLISION, STALE };
enum {
    READY, H_OPEN, H_TRIM, H_TRIM_SYNC, H_COPY, H_COPY_END, H_COPY_SYNC,
    H_INSTALL, H_INSTALL_SYNC, H_SETTLE, H_APPEND, H_APPEND_END, H_LOG_SYNC,
    H_HEAD, H_HEAD_END, H_HEAD_SYNC, H_MARK, H_RENAME, H_DIR_SYNC, H_CLEAR,
    H_REPLY, O_CHOOSE, O_STAGE, O_END, O_SYNC, O_MARK, O_RENAME, O_DIR_SYNC,
    O_CLEAR, O_REUSE
};
enum Mutation { SAFE, NO_DIR, NO_SECOND, NO_REUSE, NO_REPAIR, NO_HEAD_REPAIR, SYNC_ONLY,
                NO_STAGE_SYNC, NO_INSTALL_SYNC, TRUNCATE };
enum Failure { OK, ARCHIVE_LOST, CHILD_LOST, SECOND_WINNER, LOG_LOST, HEAD_LOST,
               WRONG_REPLY, BAD_BOUNDARY, STUCK };

typedef unsigned char Byte;
typedef struct {
    Byte phase[2], pc[2];
    Byte log, disk_log, head, disk_head, head_mark;
    Byte copy, clean_log, clean_head; /* 0/1/2 copy: none, renamed, failed sync */
    Byte names, disk_names, disk_bytes, clean_names, pending, target, replacing;
    Byte ack, retry;
} State;

typedef struct {
    State s;
    size_t parent, next;
    int actor;
    const char *step;
} Node;

static size_t bucket[BUCKETS], count, capacity, current, edges, terminal, retried;
static Node *queue;
static int pairing;
static enum Mutation mutation;
static enum Failure violation;

static int full(int x) { return x == A || x == B; }
static int prefix(int x) { return full(x) ? x : ROOT; }
static int request(int i) { return pairing == SAME || i == 0 ? A : B; }
static int history(int pc) { return pc >= H_OPEN && pc < O_CHOOSE; }
static int objects(int pc) { return pc >= O_CHOOSE; }

static enum Failure check(State s) {
    if (s.ack && (s.disk_log != s.ack || s.log != s.ack)) return LOG_LOST;
    if (full(s.head) && s.head != s.log) return BAD_BOUNDARY;
    if (full(s.disk_head) && s.disk_head != s.disk_log) return BAD_BOUNDARY;
    /* Even a complete unsynced append may survive and be adopted. */
    if (full(s.log)) {
        int durable = s.disk_names & s.disk_bytes;
        if (!(durable & s.log)) return ARCHIVE_LOST;
        if ((durable & CHILD) != CHILD) return CHILD_LOST;
    }
    return OK;
}

static void trace(size_t n) {
    if (!n) return;
    const Node *p = &queue[n - 1];
    trace(p->parent);
    if (p->actor < 2) printf(" -> W%d %s", p->actor + 1, p->step);
    else {
        printf("%s%s", p->parent ? " -> " : "", p->step);
        if (!p->parent && p->s.head == ABSENT) printf(", no head");
    }
}

static void step(State s, int i, const char *label, enum Failure error) {
    if (violation) return;
    edges++;
    violation = error ? error : check(s);
    if (violation) {
        trace(current);
        if (i < 2) printf(" -> W%d %s", i + 1, label);
        else printf(" -> %s", label);
        return;
    }
    /* State consists entirely of bytes. Compare the complete key on collision. */
    uint32_t h = 2166136261u;
    for (size_t j = 0; j < sizeof s; ++j) h = (h ^ ((Byte *)&s)[j]) * 16777619u;
    size_t *slot = &bucket[h % BUCKETS];
    for (size_t n = *slot; n; n = queue[n - 1].next)
        if (!memcmp(&queue[n - 1].s, &s, sizeof s)) return;
    if (count == capacity) {
        if (capacity > SIZE_MAX / 2 / sizeof(Node)) exit(2);
        capacity = capacity ? capacity * 2 : 1024;
        Node *larger = realloc(queue, capacity * sizeof(Node));
        if (!larger) { perror("history crash queue"); exit(2); }
        queue = larger;
    }
    queue[count] = (Node){s, current, *slot, i, label};
    *slot = ++count;
}

static void release(State *s, int i, int phase) {
    if (objects(s->pc[i])) {
        s->target = s->replacing = 0;
        s->disk_bytes &= s->names; /* An abandoned private stage is unreachable. */
    }
    s->pc[i] = READY;
    s->phase[i] = phase;
}

static void crash(State s, int i, const char *label) {
    release(&s, i, FIRST);
    step(s, i, label, OK);
}

/* Unlike process death, power loss selects surviving bytes and names, then
 * forgets both PCs and the clean cache. Unsynced log appends can also tear.
 * A synced replacement inode can only be selected whole. A cache can be
 * deleted or reverted. Both lock marks can survive independently of names,
 * including a stale ID whose object is missing or already durable. */
static void power(State s) {
    release(&s, 0, FIRST);
    release(&s, 1, FIRST);
    int logs[] = {s.disk_log, s.log, TORN};
    /* Even after a recovery rename the old inode may contain a torn append. */
    int nlog = s.disk_log == s.log ? 1 : (!full(s.disk_log) && full(s.log) ? 3 : 2);
    int heads[] = {s.disk_head, s.head, ROOT, ABSENT};
    static const Byte marks[] = {0, A, B, BLOB, REF};
    int optional = s.names & ~s.disk_names;
    for (int names = optional; ; names = (names - 1) & optional) {
        for (int l = 0; l < nlog; ++l) for (int h = 0; h < 4; ++h) {
            if ((h > 0 && heads[h] == heads[0]) || (h > 1 && heads[h] == heads[1])) continue;
            State t = s;
            t.names = t.disk_names = s.disk_names | names;
            t.disk_bytes &= t.names;
            t.head = t.disk_head = heads[h];
            t.log = t.disk_log = logs[l];
            t.copy = t.clean_log = t.clean_head = t.clean_names = 0;
            for (t.head_mark = 0; t.head_mark <= 1; ++t.head_mark)
                for (size_t m = 0; m < sizeof marks / sizeof *marks; ++m) {
                    t.pending = marks[m];
                    step(t, 2, h == 3 ? "power, delete head" : h == 2 ? "power, restore root head" :
                         l == 2 ? "power, torn tail" : "power", OK);
                }
        }
        if (!names) break;
    }
}

/* Failed sync can leave visible, clean state. A later bare sync then
 * succeeds without persisting it. A fresh write/rename clears just its own
 * failure. Death before and after each sync also covers omission and a
 * reported error with the whole operation already durable. */
static void faults(State s, int i) {
    if (s.phase[i] == DONE) return;
    crash(s, i, "die");
    switch (s.pc[i]) {
    case H_LOG_SYNC: case H_TRIM_SYNC: s.clean_log = 1; break;
    case H_INSTALL_SYNC: s.copy = 2; break;
    case H_DIR_SYNC: s.clean_head = 1; break;
    case O_DIR_SYNC: case O_REUSE: s.clean_names |= s.names & ~s.disk_names; break;
    case H_COPY_SYNC: case H_HEAD_SYNC: case O_SYNC: break;
    default: return;
    }
    crash(s, i, "sync fails, uncertain");
}

/* Compare the observed answer to the durable winner, independently of the
 * visible history used by settlement. Include replies to both forced retries. */
static void reply(State s, int i, enum Answer actual) {
    static const char *label[] = {"written", "recorded", "action-conflict", "stale"};
    enum Failure error = OK;
    enum Answer expected = s.disk_log == request(i)
        ? (s.phase[i] == WRITING && !s.ack && !s.retry ? WRITTEN : RECORDED)
        : (pairing == CONFLICT ? COLLISION : STALE);
    if (!full(s.disk_log) || actual != expected) error = WRONG_REPLY;
    else if (s.disk_head != s.disk_log) error = HEAD_LOST;
    if (actual == WRITTEN || actual == RECORDED) s.ack = request(i);
    release(&s, i, DONE);
    if (s.retry && s.phase[1 - i] == DONE) {
        /* Both possible last repliers for every possible winner. */
        retried |= 1u << (i + (s.disk_log == B ? 2 : 0));
    }
    step(s, i, label[actual], error);
}

static void advance(State s, int i) {
    int other = s.pc[1 - i], pc = s.pc[i], phase = s.phase[i], tuple = request(i);
    if (phase == DONE) return;
    const char *event = NULL;
#define NEXT(to, what) do { s.pc[i] = (to); event = (what); } while (0)
    switch (pc) {
    case READY:
        /* A client re-puts lost child objects before reissuing the request.
         * The birth writer itself only stages its validated archive. */
        if (phase == PUT || (s.names & CHILD) != CHILD) {
            if (objects(other)) return;
            NEXT(O_CHOOSE, phase == PUT ? "lock objects" : "client re-put");
        } else {
            if (history(other)) return;
            NEXT(H_OPEN, phase == FIRST ? "first lock" : "second lock");
        }
        break;
    case O_CHOOSE:
        if (mutation == NO_REUSE && phase == PUT && (s.names & tuple)) {
            release(&s, i, SECOND);
            event = "omit reuse sync";
        } else if (s.pending && !(s.names & s.pending)) {
            s.pending = 0;
            NEXT(O_CHOOSE, "discard mark before rename");
        } else if (s.pending && mutation != NO_REPAIR) {
            s.target = s.pending;
            s.replacing = 1;
            NEXT(O_STAGE, "repair pending name");
        } else if ((s.names & CHILD) != CHILD) {
            s.target = s.names & BLOB ? REF : BLOB;
            NEXT(O_STAGE, "missing child object");
        } else if (phase == FIRST) {
            release(&s, i, FIRST);
            event = "child restored";
        } else if (s.names & tuple) {
            NEXT(O_REUSE, "reuse archive");
        } else {
            s.target = tuple;
            NEXT(O_STAGE, "new archive");
        }
        break;
    case O_STAGE: NEXT(O_END, "partial stage"); break;
    case O_END: NEXT(O_SYNC, "complete stage"); break;
    case O_SYNC:
        if (mutation != NO_STAGE_SYNC) s.disk_bytes |= s.target;
        NEXT(O_MARK, mutation == NO_STAGE_SYNC ? "omit stage sync" : "sync stage");
        break;
    case O_MARK: s.pending = s.target; NEXT(O_RENAME, "mark object"); break;
    case O_RENAME:
        s.names |= s.target;
        s.clean_names &= ~s.target;
        NEXT(O_DIR_SYNC, "rename object");
        break;
    case O_DIR_SYNC:
        if (mutation != NO_DIR) s.disk_names |= s.names & ~s.clean_names;
        NEXT(O_CLEAR, mutation == NO_DIR ? "omit objects sync" : "sync objects");
        break;
    case O_CLEAR:
        s.pending = 0;
        if (s.replacing || phase == FIRST) {
            s.target = s.replacing = 0;
            NEXT(O_CHOOSE, "clear object mark");
        } else {
            release(&s, i, SECOND);
            event = "unlock objects";
        }
        break;
    case O_REUSE:
        s.disk_names |= s.names & ~s.clean_names;
        release(&s, i, SECOND);
        event = "sync reused names";
        break;
    case H_OPEN:
        if (s.head != prefix(s.log)) {
            if (mutation == TRUNCATE && full(s.log)) {
                State cut = s;
                cut.log = ROOT;
                crash(cut, i, "die after truncating live prefix");
            }
            if (mutation == SYNC_ONLY && full(s.log)) {
                if (!s.clean_log) s.disk_log = s.log;
                NEXT(H_HEAD, "bare log resync");
            } else NEXT(H_COPY, "recover complete prefix");
        } else if (s.log == TORN) {
            NEXT(H_TRIM, "torn tail");
        } else if (s.head_mark) {
            if (mutation == NO_HEAD_REPAIR) {
                if (!s.clean_head) s.disk_head = s.head;
                NEXT(H_SETTLE, "bare head resync");
            } else NEXT(H_HEAD, "repair pending head");
        } else NEXT(H_SETTLE, "matching head");
        break;
    case H_TRIM: s.log = ROOT; NEXT(H_TRIM_SYNC, "trim torn tail"); break;
    case H_TRIM_SYNC:
        s.disk_log = ROOT;
        NEXT(s.head_mark ? H_HEAD : H_SETTLE, "sync trim");
        break;
    case H_COPY: NEXT(H_COPY_END, "partial recovery copy"); break;
    case H_COPY_END: NEXT(H_COPY_SYNC, "complete recovery copy"); break;
    case H_COPY_SYNC: NEXT(H_INSTALL, "sync recovery copy"); break;
    case H_INSTALL:
        s.log = prefix(s.log);
        s.copy = 1;
        s.clean_log = 0;
        NEXT(H_INSTALL_SYNC, "rename recovery log");
        break;
    case H_INSTALL_SYNC:
        if (mutation == NO_INSTALL_SYNC) {
            NEXT(H_HEAD, "omit log name sync");
        } else {
            s.disk_log = s.log;
            s.copy = 0;
            NEXT(H_HEAD, "sync log name");
        }
        break;
    case H_SETTLE:
        if (full(s.log) && !(phase == SECOND && mutation == NO_SECOND)) {
            if (s.log == tuple) {
                NEXT(H_REPLY, "known tuple");
            } else {
                reply(s, i, pairing == CONFLICT ? COLLISION : STALE);
                return;
            }
        } else if (phase == FIRST) {
            release(&s, i, PUT);
            event = "release at root";
        } else {
            s.phase[i] = WRITING;
            NEXT(H_APPEND, mutation == NO_SECOND ? "omit second settlement" : "tip still root");
        }
        break;
    case H_APPEND:
        if (full(s.log)) { step(s, i, "append at moved tip", SECOND_WINNER); return; }
        s.log = TORN;
        s.clean_log = 0;
        NEXT(H_APPEND_END, "partial append");
        break;
    case H_APPEND_END: s.log = tuple; NEXT(H_LOG_SYNC, "complete append"); break;
    case H_LOG_SYNC: s.disk_log = s.log; NEXT(H_HEAD, "sync log"); break;
    case H_HEAD: NEXT(H_HEAD_END, "partial head"); break;
    case H_HEAD_END: NEXT(H_HEAD_SYNC, "complete head"); break;
    case H_HEAD_SYNC: NEXT(H_MARK, "sync head"); break;
    case H_MARK: s.head_mark = 1; NEXT(H_RENAME, "mark head"); break;
    case H_RENAME:
        s.head = s.log;
        s.clean_head = 0;
        NEXT(H_DIR_SYNC, "rename head");
        break;
    case H_DIR_SYNC:
        if (s.copy == 1) { s.disk_log = s.log; s.copy = 0; }
        if (!s.clean_head) s.disk_head = s.head;
        NEXT(H_CLEAR, "sync head name");
        break;
    case H_CLEAR:
        s.head_mark = 0;
        NEXT(phase == WRITING ? H_REPLY : H_SETTLE, "clear head mark");
        break;
    case H_REPLY:
        reply(s, i, phase == WRITING ? WRITTEN : RECORDED);
        return;
    default: abort();
    }
    step(s, i, event, OK);
#undef NEXT
}

/* Each seed has durable child bytes. One object's publication can still be
 * visible after its directory sync failed. Both writers share the child. */
static void seed(int archives, int pending, const char *label) {
    State s = {0};
    s.names = s.disk_bytes = CHILD | archives;
    s.disk_names = s.names & ~pending;
    s.clean_names = s.pending = pending;
    step(s, 2, label, OK);
    s.head = s.disk_head = ABSENT;
    step(s, 2, label, OK);
}

static void explore(int pair, enum Mutation change, int pending) {
    pairing = pair;
    mutation = change;
    current = count = edges = terminal = retried = 0;
    violation = OK;
    memset(bucket, 0, sizeof bucket);
    if (!pending) seed(0, 0, "fresh");
    if (change == SAFE) {
        seed(A, 0, "reuse A");
        seed(A | B, 0, "reuse both");
        if (pair != SAME) seed(B, 0, "reuse B");
    }
    if (change == SAFE || pending == A) seed(A, A, "failed archive sync");
    if (change == SAFE || pending == REF) seed(A, REF, "failed REF sync");
    if (change == SAFE || pending == BLOB) seed(A, BLOB, "failed blob sync");
    for (current = 1; current <= count && !violation; ++current) {
        State s = queue[current - 1].s;
        if (s.phase[0] == DONE && s.phase[1] == DONE) {
            terminal++;
            if (!s.ack) { step(s, 2, "no winner", WRONG_REPLY); return; }
            if (!s.retry) {
                s.retry = 1;
                release(&s, 0, FIRST);
                release(&s, 1, FIRST);
                step(s, 2, "retry both", OK);
            }
        } else {
            size_t before = edges;
            for (int i = 0; i < 2; ++i) advance(s, i);
            if (edges == before) step(s, 2, "both blocked", STUCK);
            for (int i = 0; i < 2; ++i) faults(s, i);
        }
        power(s);
    }
}

int main(void) {
    static const char *pairs[] = {"same", "conflict", "rivals"};
    static const char *errors[] = {"none", "archive not durable", "child not durable",
        "second winner", "acknowledged log lost", "head not durable", "wrong reply",
        "head ahead of log", "blocked"};
    static const struct {
        const char *label;
        enum Mutation change;
        enum Failure expected;
        int pending;
    } controls[] = {
        {"omit objects directory sync", NO_DIR, ARCHIVE_LOST, 0},
        {"omit second settlement", NO_SECOND, SECOND_WINNER, 0},
        {"omit reuse sync over failed blob", NO_REUSE, CHILD_LOST, BLOB},
        {"skip pending blob repair", NO_REPAIR, CHILD_LOST, BLOB},
        {"skip pending REF repair", NO_REPAIR, CHILD_LOST, REF},
        {"skip pending archive repair", NO_REPAIR, ARCHIVE_LOST, A},
        {"bare head resync", NO_HEAD_REPAIR, HEAD_LOST, 0},
        {"bare log resync", SYNC_ONLY, BAD_BOUNDARY, 0},
        {"omit object stage sync", NO_STAGE_SYNC, ARCHIVE_LOST, 0},
        {"omit recovery directory sync", NO_INSTALL_SYNC, BAD_BOUNDARY, 0},
        {"truncate during recovery", TRUNCATE, LOG_LOST, 0},
    };
    for (int pair = SAME; pair <= RIVALS; ++pair) {
        explore(pair, SAFE, 0);
        if (violation || !terminal || retried != (pair == SAME ? 3 : 15)) {
            fprintf(stderr, "\nhistory crash %s: %s, %zu terminal, retry orders %zu\n",
                    pairs[pair], errors[violation], terminal, retried);
            return 1;
        }
        printf("ok history crash %s: %zu states, %zu edges, %zu terminal, both retry orders\n",
               pairs[pair], count, edges, terminal);
    }
    size_t n = sizeof controls / sizeof *controls;
    for (size_t j = 0; j < n; ++j) {
        printf("control %s: ", controls[j].label);
        explore(controls[j].change == NO_HEAD_REPAIR ? SAME : RIVALS,
                controls[j].change, controls[j].pending);
        printf(" => %s\n", errors[violation]);
        if (violation != controls[j].expected) {
            fprintf(stderr, "expected %s\n", errors[controls[j].expected]);
            return 1;
        }
    }
    free(queue);
    printf("ok history crash: 0 violations, %zu/%zu controls detected\n", n, n);
    return 0;
}
