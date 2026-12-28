open A
drop A 5
delay A 3 7
duplicate A 4 3
hex A 00010203Ff00Fe80deadbeefabcdef0123456789
hex B 0d0a20ff
tick 4
snapshot
tick 3
snapshot
tick 20
close A
tick 10
end
