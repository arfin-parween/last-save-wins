#!/usr/bin/env bash
# bash check.sh before|first-fix|after
cd "$(dirname "$0")" || exit
PY=$(command -v python || command -v python3)
case $1 in
  before) how=(--save "PUT /products/{id}" --send all) ;;
  first-fix) how=(--save "PATCH /products/{id}" --send changed) ;;
  after) how=(--save "PATCH /products/{id}" --send changed --version version) ;;
esac
"$PY" ../../scripts/savecheck.py --serve "$PY $1/app.py --port {port}" "${how[@]}" \
  --create 'POST /products {"name": "Lamp", "description": "A lamp", "price": 100, "stock": 10, "tags": ["new"], "approved": false}' \
  --load "GET /products/{id}" --delete "DELETE /products/{id}" --text description \
  --edits 'different fields: {"price": 90} | {"name": "Desk lamp"}' \
  --edits 'the same field: {"price": 90} | {"price": 120}' \
  --edits 'both add a tag: {"tags+": "sale"} | {"tags+": "led"}' \
  --edits 'both sell one: {"stock+": -1} | {"stock+": -1}' \
  --together 'approved while the price changes: {"price": 900} | {"approved": true}'
