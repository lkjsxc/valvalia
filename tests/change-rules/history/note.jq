# Validate the *full* checker's note before projecting any evidence. Count
# functions in the two input IR files independently of the JSON population.
def complete:
    .counts as $n | .changes as $facts |
    [$facts[] | select(.kind=="instance")] as $instances |
    [.impact.affected, .impact.unknown, .impact.unaffected] as $classes |
    [$classes[].instances[]] as $names |
    .version == 1 and .level == "checked-ir" and .correspondence == "checked-canonical-instance" and
    $n.parent_instances == $old and $n.candidate_instances == $new and
    $n.identical + $n.modified + $n.removed == $old and
    $n.identical + $n.modified + $n.added == $new and
    $n.by_kind.instance == $n.modified + $n.added + $n.removed and
    ([$instances[]|select(.before=="absent")]|length) == $n.added and
    ([$instances[]|select(.after=="absent")]|length) == $n.removed and
    $n.omitted == 0 and ($facts|length) == ([$n.by_kind[]]|add) and
    ($facts|unique_by([.kind,.identity])|length) == ($facts|length) and
    all($facts[]; .level=="checked-ir" and .before!=.after) and
    all($n.by_kind|to_entries[]; .key as $k | .value == ([$facts[]|select(.kind == $k)]|length)) and
    all($classes[]; .omitted == 0 and .count == (.instances|length)) and
    ($names|length) == $new and ($names|unique|length) == $new and
    all($instances[]; .identity as $id |
        if .after=="absent" then ($names|index($id))==null
        else ($classes[0].instances|index($id))!=null end);

# Reading the clock introduces io::word and its exact eight-byte guard.
# All other presence changes have no declared bound or clauses.
def expected_promises:
    [.changes[] | select(.kind=="requires" or .kind=="ensures" or .kind=="ceiling")] as $rows |
    ($rows | map(select(.kind=="requires" and .identity=="ir:std::io::word"))) ==
        (if $candidate=="clock" then
            [{identity:"ir:std::io::word", kind:"requires", level:"checked-ir", origin:"std",
              before:"absent", after:"clauses=1 sha256=f32311acdbccbeaa5b520cd51d637ef7e9df7f73f96f2ae30baf80cc03ca3379"}]
         else [] end) and
    all($rows[] | select(.kind!="requires" or .identity!="ir:std::io::word");
        (.before=="absent" or .after=="absent") and
        (if .before=="absent" then .after else .before end) as $value |
        if .kind=="ceiling" then $value=="undeclared" else ($value|startswith("clauses=0 ")) end);

# Count concrete helpers on the unaffected side of the repair. A different
# library method cannot stand in for one of these just by preserving the total.
def library_helpers:
    def instances($prefix): map(select(startswith($prefix))) | length;
    .impact.unaffected.instances |
    instances("ir:std::fmt::Formatter<'_>::pad_with_precision<") == 1 and
    instances("ir:std::hash_map::HashMap<K, V, S>::is_empty<") == (if $root=="main" then 1 else 2 end) and
    (if $root=="revision" then
        instances("ir:std::ordered_map::BTreeMap<IR, V>::ensure_sentinel<") == 10 and
        instances("ir:std::ordered_map::BTreeMap<IR, V>::key_at<") == 10 and
        instances("ir:std::ordered_map::BTreeMap<IR, V>::position<") == 10 and
        (map(select(startswith("ir:<Vec<T> as std::sequence::VecAccess<T>>::is_empty<") and
                    contains(";T=std::ordered_map::Node<"))) | length) == 10
    else true end);

def repair:
    .counts as $n | $n.by_kind as $k |
    [.changes[] | select(.kind=="instance") | .identity] as $local |
    ($n | [.identical,.modified,.added,.removed]) as $definitions |
    ($k | [.authority,.ceiling,.requires,.ensures,.signature]) as $contracts |
    ($k | [.layout,."type-identity",.destructor]) as $types |
    (.impact | [.affected.count,.unaffected.count,.unknown.count]) as $partition |
    (.operation_sites | [(map(.added|length)|add), (map(.removed|length)|add)]) as $sites |
    ((.impact.affected.instances - $local)|sort) as $callers |
    library_helpers and
    (if $root=="main" then
        $definitions == [168,6,3,2] and $contracts == [8,5,5,5,10] and $types == [9,9,0] and
        $partition == [11,166,0] and $sites == [18,6] and
        $callers == ["ir:cut","ir:main"] and
        (.impact.unaffected.instances | index("ir:history_write::settle") != null)
    else
        $definitions == [850,15,7,2] and $contracts == [18,9,9,9,16] and $types == [13,13,0] and
        $partition == [29,843,0] and $sites == [57,21] and
        any(.operation_sites[]; .identity=="ir:verify_records" and
            .removed==[] and .added==["reply(_, _)"]) and
        $callers == ["ir:birth::put","ir:cut_birth_v1","ir:join","ir:join_guarded_v1",
                     "ir:publish_birth_v1","ir:submit","ir:verify_birth_v1"] and
        (.impact.unaffected.instances |
            index("ir:inspect_birth_v1") != null and
            index("ir:std::cmp::__valvalia_total_code<T=Vec<u8>>") != null and
            index("ir:std::cmp::__valvalia_total_code<T=std::string::String>") != null)
    end) and
    any(.operation_sites[]; (.identity|startswith("ir:history_store::Store::open<")) and
        (.removed|index("file_truncate(_, _)") != null) and
        (.added|index("file_sync(_)") != null and
            index("std::io::__valvalia_directory_rename(_, \".log-next\", \"log\")") != null)) and
    any(.operation_sites[]; (.identity|startswith("ir:history_store::Store::publish_head<")) and
        .added==["file_truncate(_, _)","file_truncate(_, _)"]);

# Report both directions for every changed host or child entry. Keep the
# canonical identity, operation difference and any positional grant change.
def delta($from; $to):
    [.changes[] | select(.kind=="authority" and ((.before + .after)|contains(";"))) |
        (.[$from]|split(";")) as $a | (.[$to]|split(";")) as $b |
        ((($a[0] // "")|split(",")) - (($b[0] // "")|split(","))) as $ops |
        select($ops!=[] or $a[1]!=$b[1]) |
        .identity + " " + ($ops|join(",")) +
            (if $a[1]!=$b[1] then " " + ($a[1] // "absent") else "" end)] | sort | join("\n");

if (complete|not) then error("incomplete checked note")
elif (expected_promises|not) then error("unexpected ceiling or promise")
elif $historical and (repair|not) then error("wrong repair facts or caller partition")
else [$root+" authority", delta("before";"after"), delta("after";"before")] end
