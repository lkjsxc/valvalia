open A
drop B 1
delay B 3 3
duplicate A 4 4
send A West-to-East
send B East-to-West
tick 14
send A and-back
send B arrives
tick 4
snapshot
close A
tick 30
end
