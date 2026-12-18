Add a `priority` field to tasks in the `todo` package. Allowed values are `low`,
`medium` and `high`; the default is `medium`; any other value raises `ValueError`
when a `Task` is created.

- `todo/model.py`: the `Task` dataclass gains `priority`.
- `todo/storage.py`: priority is saved and loaded; files written before this change
  (without the field) load with `medium`.
- `todo/cli.py`: `add` takes `--priority`; `list` takes `--sort priority`, which
  orders high, then medium, then low, keeping insertion order within a level.
- `README.md`: document the new `--priority` option and `--sort priority`.
