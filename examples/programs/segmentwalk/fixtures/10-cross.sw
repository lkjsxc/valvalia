open A
open B
drop A 1
delay B 2 3
duplicate B 1 6
send A northbound
send B southbound
tick 18
close B
tick 12
end
