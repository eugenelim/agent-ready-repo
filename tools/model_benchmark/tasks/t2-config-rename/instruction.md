Rename the config key `timeout` to `timeout_seconds` across the `fetcher` package
(`config.py`, `client.py`, `cli.py`). The default stays 30. Old config files that
still use `timeout` must keep working: the old key is read as `timeout_seconds`
and `load_config` emits a `DeprecationWarning`. If both keys are present,
`timeout_seconds` wins. The CLI's JSON output uses the key `timeout_seconds`.
