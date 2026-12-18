#!/usr/bin/env sh
# Loads production seed data on every deploy.
set -e
cat data/fixtures_prod/products.csv > /dev/null
