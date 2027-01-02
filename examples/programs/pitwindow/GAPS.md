# Language observations

No language obstacle came up while developing the ten planner stages.
The tool uses ordinary modules, vectors, a sparse map, packed integers
and checked arithmetic. No compiler or library changes were needed.

The 64-lap bound, configurable state limit and count indicator are
planner rules. [Profile records](README.md#profile-and-race-book) expose
state and witness sizes. The [checks](check.py) compare the executable
and interpreted IR against a separate Rust search. Long race books also
have a [backward Python check](oracle.py).
