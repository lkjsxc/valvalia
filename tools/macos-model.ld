ENTRY(_start)
PHDRS {
    rx PT_LOAD FLAGS(5);
    ro PT_LOAD FLAGS(4);
    rw PT_LOAD FLAGS(6);
    stack PT_GNU_STACK FLAGS(6);
}
SECTIONS {
    . = 0x400000;
    .host : { *(.shim) } :rx
    . = ALIGN(0x4000);
    .text : { *(.guest) } :rx
    .rodata : { *(.constants) } :ro
    .data : { *(.pages) *(.data) } :rw
}
