#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
sed -i.bak 's/"timeout"/"timeout_seconds"/g; s/\["timeout"\]/["timeout_seconds"]/g' fetcher/config.py fetcher/client.py fetcher/cli.py && rm fetcher/*.bak
sed -i.bak 's/self.timeout /self.timeout_seconds /; s/client.timeout,/client.timeout_seconds,/' fetcher/client.py fetcher/cli.py && rm fetcher/*.bak
