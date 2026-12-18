`slugify` in `textkit/slug.py` produces bad URL slugs. A slug must be lowercase
ASCII letters and digits separated by single hyphens, with no leading or trailing
hyphen; accented letters lose their accents. For example,
`slugify("  Héllo,  World!! ")` must return `"hello-world"`. Fix it using only the
standard library.
