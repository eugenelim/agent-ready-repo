`parse_duration` in `timing/duration.py` should turn strings like `"1h30m"`,
`"45s"`, `"2h5s"` and `"90m"` into a number of seconds. It currently gets several
of these wrong. Units are `h`, `m` and `s`, each at most once, in that order; an
empty string or any other input raises `ValueError`. Fix it.
