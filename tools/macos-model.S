// Linux-only witness for the Darwin C calling convention. The linker
// inserts a complete, unmodified Mach-O __TEXT. Apply dyld rebases to
// __DATA_CONST before making it read-only. Bind __la_symbol_ptr in data.
.ifdef REFUSE_ROLLBACK
    .set FIRST_GUARD_FAILS,1
.endif

.section .shim,"ax"
.global _start
_start:
    ldr x0,[sp]
    add x1,sp,#8
    add x2,x1,x0,lsl #3
    add x2,x2,#8
    mov x29,xzr
    mov x18,#0x1d
    mov x8,#0x03c00000
    msr fpcr,x8
    bl guest_main
bad:
    mov w0,#125
    mov x8,#93
    svc #0
    brk #0

.macro enter
    mrs x8,fpcr
    cbnz x8,bad
    cmp x18,#0x1d
    b.ne bad
    mov x8,sp
    tst x8,#15
    b.ne bad
    add x8,x8,#64
    cmp x29,x8
    b.ne bad
    ldr x8,[x29]
    cbnz x8,bad
.endm

// During guard injection, track the exact mapping and stage. The only
// legal sequence is map (1), guard refusal (2), release (3), second map
// (4), protection (5). A failed release (6) has to be terminal.
.macro guard
    adrp x9,guard_state
    add x9,x9,:lo12:guard_state
    ldr x10,[x9,#16]
.endm

shim___exit:
    enter
.ifdef REFUSE_REMAP
    // A failed replacement leaves the old allocation live until exit.
    adrp x9,resize_state
    add x9,x9,:lo12:resize_state
    ldp x10,x11,[x9]
    cmp x11,#1
    b.ne bad
    cbz x10,bad
    ldr x12,[x10,#16]
    cmp x12,#7
    b.ne bad
.endif
.ifdef FIRST_GUARD_FAILS
    guard
.ifdef REFUSE_ROLLBACK
    cmp x10,#6
.else
    cmp x10,#5
.endif
    b.ne bad
.endif
    mov x8,#93
    svc #0
    brk #0
shim__signal:
    enter
    cmp w0,#13
    b.ne bad
    cmp x1,#1
    b.ne bad
.ifdef REFUSE_SIGNAL
    mov x0,#-22
    b result
.endif
    adrp x1,ignore
    add x1,x1,:lo12:ignore
    mov x2,xzr
    mov x3,#8
    mov x8,#134
    svc #0
    b result
shim__mmap:
    enter
    cbnz x0,bad
    cmp x2,#3
    b.ne bad
    mov x9,#0x1002
    cmp w3,w9
    b.ne bad
    cmn w4,#1
    b.ne bad
    cbnz x5,bad
.ifdef REFUSE_STACK
    mov x0,#-12
    b result
.endif
.ifdef REFUSE_REMAP
    // In runtime_pressure the first dedicated Vec mapping has a
    // 16-byte header. Slab regions and stack mappings use whole pages.
    and x9,x1,#4095
    cmp x9,#16
    b.ne 1f
    adrp x9,resize_state
    add x9,x9,:lo12:resize_state
    ldr x10,[x9]
    cbz x10,1f
    mov x10,#1
    str x10,[x9,#8]
    mov x0,#-12
    b result
1:
.endif
    mov x3,#0x22
    mov x8,#222
    svc #0
.ifdef REFUSE_REMAP
    and x9,x1,#4095
    cmp x9,#16
    b.ne 1f
    tbnz x0,#63,bad
    adrp x9,resize_state
    str x0,[x9,:lo12:resize_state]
1:
.endif
.ifdef FIRST_GUARD_FAILS
    guard
    cmp x10,#5
    b.eq 2f
    tbnz x0,#63,bad
    cbz x10,1f
    cmp x10,#3
    b.ne bad
    ldr x11,[x9,#8]
    sub x11,x11,#16384
    lsr x11,x11,#1
    and x11,x11,#-4096
    add x11,x11,#16384
    cmp x1,x11
    b.ne bad
1:
    stp x0,x1,[x9]
    add x10,x10,#1
    str x10,[x9,#16]
2:
.endif
    b result
shim__mprotect:
    enter
    cmp x1,#16384
    b.ne bad
    cbnz w2,bad
.ifdef FIRST_GUARD_FAILS
    guard
    ldr x11,[x9]
    cmp x0,x11
    b.ne bad
    cmp x10,#4
    b.eq 1f
    cmp x10,#1
    b.ne bad
    mov x10,#2
    str x10,[x9,#16]
    mov x0,#-12
    b integer
1:
    mov x10,#5
    str x10,[x9,#16]
.endif
    mov x8,#226
    svc #0
    b integer
shim__munmap:
    enter
.ifdef REFUSE_REMAP
    adrp x9,resize_state
    ldr x9,[x9,:lo12:resize_state]
    cmp x0,x9
    b.eq bad
.endif
.ifdef FIRST_GUARD_FAILS
    guard
    cmp x10,#5
    b.eq 1f
    cmp x10,#2
    b.ne bad
    ldp x11,x12,[x9]
    cmp x0,x11
    b.ne bad
    cmp x1,x12
    b.ne bad
.ifdef REFUSE_ROLLBACK
    mov x10,#6
    str x10,[x9,#16]
    mov x0,#-22
    b integer
.endif
    mov x10,#3
    str x10,[x9,#16]
1:
.endif
    mov x8,#215
    svc #0
.ifdef FIRST_GUARD_FAILS
    cbnz x0,bad
.endif
integer:
    // Only the low word of an int result is specified.
    cmp x0,#0
    b.ge 1f
    neg w9,w0
    adrp x10,errnum
    str w9,[x10,:lo12:errnum]
    mov x0,#-1
1:
    movk x0,#0x8123,lsl #48
    b poison
shim__clock_gettime:
    enter
    cbz w0,1f
    cmp w0,#6
    b.ne bad
    mov x9,#3
    mov x10,#31
    b 2f
1:
.ifdef EFFECT_ERRORS
    mov x9,#-1
.else
    mov x9,#17
.endif
    mov x10,#99
2:
    stp x9,x10,[x1]
    mov x0,#0
    b integer
shim__getentropy:
    enter
    // Check the count limit and retry on an injected EINTR. Fill only
    // the requested bytes with known test data, including a short tail.
    cbz x1,bad
    cmp x1,#256
    b.hi bad
    adrp x9,chunks
    add x9,x9,:lo12:chunks
    ldr w10,[x9]
    add w10,w10,#1
    str w10,[x9]
    cmp w10,#1
    b.ne 1f
    mov x0,#-4
    b integer
1:
.ifdef EFFECT_ERRORS
    cmp w10,#3
    b.ne 2f
    mov x0,#-5
    b integer
2:
.endif
    mov w10,#90
3:
    strb w10,[x0],#1
    subs x1,x1,#1
    b.ne 3b
    mov x0,#0
    b integer
shim__read:
    enter
    mov x8,#63
    svc #0
    b result
shim__write:
    enter
.ifdef REFUSE_STDOUT
    cmp w0,#1
    b.ne 2f
    mov x0,#-35
    b result
2:
.endif
    // Force retry on EINTR and advance a short write over binary data.
    adrp x9,interrupted
    add x9,x9,:lo12:interrupted
    ldr w10,[x9]
    cbnz w10,1f
    mov w10,#1
    str w10,[x9]
    mov x0,#-4
    b result
1:
    mov x9,#7
    cmp x2,x9
    csel x2,x9,x2,hi
    mov x8,#64
    svc #0
result:
    cmp x0,#0
    b.ge poison
    neg w9,w0
    adrp x10,errnum
    str w9,[x10,:lo12:errnum]
    mov x0,#-1
    b poison
shim____error:
    enter
    adrp x0,errnum
    add x0,x0,:lo12:errnum
poison:
    // Caller-saved integer registers, including the two linker temporaries.
.irp r,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17
    mov x\r,#0x5555
.endr
    ret

.data
.balign 8
ignore:
    .quad 1,0,0,0
errnum:
    .word 0
.balign 8
guard_state:
    .quad 0,0,0
resize_state:
    .quad 0,0
interrupted:
    .word 0
chunks:
    .word 0
