# Pre existing precheck pack tests basename clash

- **Status:** Open
- **Kind:** defect

`make precheck PRECHECK_ARGS="--with-tests"` runs `pytest packs/core/tests` as one collection, which stops with 2 `import file mismatch` errors before any test runs. Two pairs of core test files share a basename in directories without `__init__.py`: `skills/author-delivery-brief/` and `skills/work-loop/` both hold `test_project_knowledge_handoff.py`, and `skills/new-spec/` and `skills/work-loop/` both hold `test_review_shape_guidance.py`. The Makefile and CI run each directory separately, so they are unaffected. Renaming one file of each pair, or running precheck's pack tests per directory, would remove the clash.
