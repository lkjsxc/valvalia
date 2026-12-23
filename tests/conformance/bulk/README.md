# Bulk scalar operations

`vec_fill` appends copies of one primitive scalar and `slice_copy` overwrites
a common prefix. The sources compare them with element loops and check that
other element types still clone once each, in order. Each `*_forged.vvair`
breaks one condition of the [checker rules](../../../docs/ir.md);
`bulk_pass.vvair` is their accepted twin.
