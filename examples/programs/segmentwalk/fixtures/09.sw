open A
tick 5
close A
tick 9
end
open A
tick 5
drop B 2
close B
tick 12
end
open B
tick 5
close A
close B
tick 8
end
open A
drop A 4
send A This-must-drain
send B reverse
tick 3
close A
tick 25
end
