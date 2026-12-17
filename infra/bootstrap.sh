#!/usr/bin/env bash
# One-time setup of the demo on an existing Google Cloud project, run by its owner.
# Safe to run again: it applies the same Terraform and adds a new Gemini key version only if asked.
#
#   GCP_PROJECT=my-project BILLING_ACCOUNT=ABCDEF-123456-ABCDEF ALERT_EMAIL=me@example.com \
#     ./infra/bootstrap.sh
#
# Runs in Google Cloud Shell, which has gcloud, terraform and your sign-in: clone the repository
# there and run this script from its checkout. On another computer sign in first with
# `gcloud auth login` and `gcloud auth application-default login`.
# Terraform shows its plan and waits for you to type yes. The Gemini key is read from the
# terminal, never from an argument.
set -euo pipefail

: "${GCP_PROJECT:?set GCP_PROJECT to the project id}"
: "${BILLING_ACCOUNT:?set BILLING_ACCOUNT to the billing account id}"
: "${ALERT_EMAIL:?set ALERT_EMAIL to the address for the US\$10 budget alert}"
REGION="${REGION:-us-central1}"
cd "$(dirname "$0")"

if [ -z "${GITHUB_REPO:-}" ]; then
  GITHUB_REPO="$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')"
fi
BUCKET="${GCP_PROJECT}-triage-tfstate"

echo "Project ${GCP_PROJECT}, region ${REGION}, repository ${GITHUB_REPO}"

gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
  iam.googleapis.com cloudbilling.googleapis.com --project "$GCP_PROJECT"

if ! gcloud storage buckets describe "gs://${BUCKET}" --project "$GCP_PROJECT" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET}" --project "$GCP_PROJECT" \
    --location "$REGION" --uniform-bucket-level-access
  gcloud storage buckets update "gs://${BUCKET}" --versioning
fi

terraform init -input=false -reconfigure \
  -backend-config="bucket=${BUCKET}" -backend-config="prefix=triage-copilot"
terraform apply \
  -var "project_id=${GCP_PROJECT}" -var "region=${REGION}" -var "github_repo=${GITHUB_REPO}" \
  -var "billing_account_id=${BILLING_ACCOUNT}" -var "alert_email=${ALERT_EMAIL}"

read -r -p "Store a Gemini API key now (from a project without billing)? [y/N] " answer
if [ "${answer}" = "y" ]; then
  read -r -s -p "Gemini API key (hidden): " key
  echo
  printf '%s' "$key" | gcloud secrets versions add gemini-api-key --project "$GCP_PROJECT" --data-file=-
  unset key
fi

PROVIDER="$(terraform output -raw workload_identity_provider)"
DEPLOYER="$(terraform output -raw deployer_service_account)"
cat <<EOF

GitHub Actions repository variables (set below when gh is signed in; otherwise add them under
Settings, Secrets and variables, Variables):
  GCP_PROJECT_ID                   ${GCP_PROJECT}
  GCP_REGION                       ${REGION}
  GCP_WORKLOAD_IDENTITY_PROVIDER   ${PROVIDER}
  GCP_DEPLOYER_SERVICE_ACCOUNT     ${DEPLOYER}
The next push to main then builds, deploys and tests the public URL.
EOF
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  gh variable set GCP_PROJECT_ID --repo "$GITHUB_REPO" --body "$GCP_PROJECT"
  gh variable set GCP_REGION --repo "$GITHUB_REPO" --body "$REGION"
  gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --repo "$GITHUB_REPO" --body "$PROVIDER"
  gh variable set GCP_DEPLOYER_SERVICE_ACCOUNT --repo "$GITHUB_REPO" --body "$DEPLOYER"
fi
