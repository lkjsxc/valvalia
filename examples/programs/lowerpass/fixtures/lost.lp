fn -5 4
block 0
in 0 0
in 1 1
lit 2 1
go 1
block 1
add 3 0 1
sub 1 1 2
br 1 2 3
block 2
mov 0 3
go 1
block 3
ret 0 3
end
