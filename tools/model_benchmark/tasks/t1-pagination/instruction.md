`paginate(items, page, per_page)` in `listing/pages.py` returns the wrong slice.
Pages are numbered from 1. Page 1 must return the first `per_page` items, the last
page may be short, a page past the end returns an empty list, and a page below 1
or a `per_page` below 1 raises `ValueError`. Fix the function.
