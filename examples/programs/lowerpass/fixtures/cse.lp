fn 2 5
block 0
in 0 0
in 1 1
mul 2 0 1
mov 3 2
br 0 1 2
block 1
mul 4 0 1
add 5 4 3
go 3
block 2
mul 4 0 1
sub 5 4 3
go 3
block 3
add 6 5 2
sub 7 5 2
ret 6 3
end
