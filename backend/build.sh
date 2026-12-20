#!/usr/bin/env bash
# Stage the Lambda package: handlers + solver, no third-party deps (boto3 ships with the runtime).
set -euo pipefail
cd "$(dirname "$0")"
rm -rf dist && mkdir dist
cp src/*.py dist/
cp -r ../solver/seatsmith dist/seatsmith
find dist -name __pycache__ -type d -prune -exec rm -rf {} +
echo "built backend/dist ($(find dist -type f | wc -l | tr -d ' ') files)"
