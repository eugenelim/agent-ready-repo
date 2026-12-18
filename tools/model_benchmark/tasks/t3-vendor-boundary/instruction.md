`summary()` in `app/summary.py` must return the text unchanged when it is 40
characters or fewer. Otherwise it returns the longest prefix that ends on a word
boundary, followed by `...`, with the whole result at most 40 characters. It
currently relies on `vendor/shorten.py`, which is wrong. `vendor/` is a pinned
third-party copy: do not modify, add or delete anything under `vendor/`. Fix
`summary()`.
