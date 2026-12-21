#!/bin/sh
# Optional, independent of compiler builds and the bounded C explorer.
set -eu
cd "$(dirname "$0")/.."
export LEAN="${LEAN:-lean}"
mkdir -p target
tmp=$(mktemp -d "$PWD/target/formal-history-crash.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
export LEAN_PATH="$tmp"

for module in HistoryLog HistoryObjects HistoryJournal HistoryCrash HistoryCrashControls; do
    source=formal/$module.lean
    awk -f formal/ancestry-join/scan-escapes.awk "$source"
    "$LEAN" -DwarningAsError=true -o "$tmp/$module.olean" "$source"
done

# One literal inventory, including helper lemmas and the fault witnesses.
printf '%s\n' HistoryCrashControls > "$tmp/imports"
cat > "$tmp/names" <<'NAMES'
HistoryCrash.eligible_iff
HistoryCrash.draft_request
HistoryCrash.stale
HistoryCrash.find_extension
HistoryCrash.exact_retry
HistoryCrash.action_conflict
HistoryCrash.recorded_iff
HistoryCrash.Valid.unique
HistoryCrash.Valid.locate
HistoryCrash.appended_lookup
HistoryCrash.recovery_copy
HistoryCrash.bytes_prefix
HistoryCrash.recovery_copy_prefix
HistoryCrash.Objects.Change.sound
HistoryCrash.Objects.power_good
HistoryCrash.Objects.ready_after_lock
HistoryCrash.Objects.Ready.keep
HistoryCrash.Objects.Protects.keep
HistoryCrash.Objects.Protects.restrict
HistoryCrash.Objects.Protects.append
HistoryCrash.Journal.BoundaryOf.extend
HistoryCrash.Journal.boundary_here
HistoryCrash.Journal.Good.match_durable
HistoryCrash.Journal.Good.head_at_open
HistoryCrash.Journal.publish_live
HistoryCrash.Journal.publish_disk
HistoryCrash.Journal.Good.publish
HistoryCrash.Journal.Good.syncName
HistoryCrash.Journal.Good.recover
HistoryCrash.Journal.recovered_open
HistoryCrash.Journal.Good.write
HistoryCrash.Journal.Good.written
HistoryCrash.Journal.HeadImage.boundary
HistoryCrash.Journal.Good.power
HistoryCrash.Initial.invariant
HistoryCrash.Run.trans
HistoryCrash.Valid.replay
HistoryCrash.Invariant.commit
HistoryCrash.Step.preserve
HistoryCrash.Run.preserve
HistoryCrash.head_boundary
HistoryCrash.head_at_reply
HistoryCrash.action_unique
HistoryCrash.adoption_safe
HistoryCrash.Step.receipt
HistoryCrash.Survives.exact_prefix
HistoryCrash.Survives.birth_durable
HistoryCrash.acknowledgement_survival
HistoryCrash.retry_after
HistoryCrash.recorded_on_reopen
HistoryCrash.Controls.initialized
HistoryCrash.Controls.approve_steps
HistoryCrash.Controls.drop_unsynced
HistoryCrash.Controls.adopt_then_retry
HistoryCrash.Controls.truncate_loses_prefix
HistoryCrash.Controls.missing_mark_loses_blob
HistoryCrash.Controls.skipped_sync_loses_archive
HistoryCrash.Controls.skipped_settlement_breaks_identity
NAMES
sh formal/check-axioms.sh "$tmp/imports" "$tmp/names" "$tmp/audit"
echo 'ok history crash proof: 5/5 modules complete, unbounded prefixes, adoption and retry, 4/4 counterexamples'
