all: bundle stamp
generated.h: version
	printf '#define BUILD ' > generated.h
	cat version >> generated.h
	printf '\n' >> generated.h
object: root.c generated.h
	cat root.c generated.h > object
bundle: object
	cat object > bundle
stamp: root.c
	cat root.c > stamp
