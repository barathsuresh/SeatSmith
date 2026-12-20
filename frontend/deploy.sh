#!/usr/bin/env bash
# Build the site against the deployed API and publish it to Amplify Hosting (manual zip deployment).
set -euo pipefail
cd "$(dirname "$0")"
API=$(terraform -chdir=../infra output -raw api_url)
APP=$(terraform -chdir=../infra output -raw amplify_app_id)
SITE=$(terraform -chdir=../infra output -raw site_url)

VITE_API_URL="$API" npm run build --silent
(cd dist && rm -f ../site.zip && zip -qr ../site.zip .)

read -r JOB URL < <(aws amplify create-deployment --app-id "$APP" --branch-name main --query '[jobId,zipUploadUrl]' --output text)
curl -sS --fail -T site.zip "$URL"
aws amplify start-deployment --app-id "$APP" --branch-name main --job-id "$JOB" >/dev/null

for _ in $(seq 1 30); do
  STATUS=$(aws amplify get-job --app-id "$APP" --branch-name main --job-id "$JOB" --query 'job.summary.status' --output text)
  [ "$STATUS" = SUCCEED ] && { echo "deployed: $SITE"; exit 0; }
  [ "$STATUS" = FAILED ] && { echo "deployment failed" >&2; exit 1; }
  sleep 3
done
echo "timed out waiting for deployment (last status: $STATUS)" >&2; exit 1
