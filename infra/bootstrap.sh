#!/usr/bin/env bash
# One-time setup of the demo on an existing Google Cloud project, run by its owner.
# Safe to run again: it applies the same Terraform, keeps an existing Cloud Run spend cap and
# adds a new Gemini key version only if asked.
#
#   GCP_PROJECT=my-project BILLING_ACCOUNT=ABCDEF-123456-ABCDEF ALERT_EMAIL=me@example.com \
#     ./infra/bootstrap.sh
#
# The demo is meant to stay inside Google Cloud's always-free tier, and two stops back that up:
# a Cloud Run spend cap of CLOUD_RUN_CAP (default 0.50, in US dollars) a month at list price,
# which pauses the service, and the Terraform billing stop, which unlinks billing from the
# project once its cost after free-tier credits reaches BILLING_STOP_AMOUNT (default 0.01, one US
# cent). A billing account in another currency must set CLOUD_RUN_CAP and BILLING_STOP_AMOUNT in
# that currency: the budget compares in the account's currency, so 0.01 pesos is 20 times less
# than one US cent and a few visits from another continent used up the free allowance.
#
# Runs in Google Cloud Shell, which has gcloud and your sign-in: clone the repository there and
# run this script from its checkout. Without terraform on the PATH it fetches Terraform, which
# needs curl and unzip. On another computer sign in first with
# `gcloud auth login` and `gcloud auth application-default login`.
# Terraform shows its plan and waits for you to type yes. The Gemini key is read from the
# terminal, never from an argument.
set -euo pipefail

: "${GCP_PROJECT:?set GCP_PROJECT to the project id}"
: "${BILLING_ACCOUNT:?set BILLING_ACCOUNT to the billing account id}"
: "${ALERT_EMAIL:?set ALERT_EMAIL to the address the billing stop writes to}"
REGION="${REGION:-us-central1}"
cd "$(dirname "$0")"

# The state bucket lives in REGION, and Cloud Storage's always-free tier covers only these.
case "$REGION" in
  us-central1 | us-east1 | us-west1) ;;
  *)
    echo "REGION must be us-central1, us-east1 or us-west1 to stay in the free tier." >&2
    exit 1
    ;;
esac

CURRENCY="$(gcloud billing accounts describe "$BILLING_ACCOUNT" --format='value(currencyCode)')"
if [ -z "${CLOUD_RUN_CAP:-}" ]; then
  if [ "$CURRENCY" != "USD" ]; then
    echo "The billing account is billed in ${CURRENCY:-a currency gcloud did not report}." >&2
    echo "Set CLOUD_RUN_CAP to about 0.50 US dollars in that currency and run again." >&2
    exit 1
  fi
  CLOUD_RUN_CAP=0.50
fi
if [ -z "${BILLING_STOP_AMOUNT:-}" ]; then
  if [ "$CURRENCY" != "USD" ]; then
    echo "The billing account is billed in ${CURRENCY:-a currency gcloud did not report}." >&2
    echo "Set BILLING_STOP_AMOUNT to about 0.01 US dollars in that currency and run again." >&2
    exit 1
  fi
  BILLING_STOP_AMOUNT=0.01
fi
if ! [[ "$BILLING_STOP_AMOUNT" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] || [ "${BILLING_STOP_AMOUNT/./}" -eq 0 ]; then
  echo "BILLING_STOP_AMOUNT must be an amount above zero such as 0.01." >&2
  exit 1
fi
if ! [[ "$CLOUD_RUN_CAP" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]]; then
  echo "CLOUD_RUN_CAP must be an amount such as 0.50." >&2
  exit 1
fi

if [ -z "${GITHUB_REPO:-}" ]; then
  GITHUB_REPO="$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')"
fi
BUCKET="${GCP_PROJECT}-triage-tfstate"

echo "Project ${GCP_PROJECT}, region ${REGION}, repository ${GITHUB_REPO}"

# Service Usage allows 120 mutate requests a minute per project, and one enable call also turns
# on every service its targets depend on, so a new project can exceed it. Each service is enabled
# on its own, skipping those already on, and a 429 is retried after a wait that doubles.
enable_services() {
  local enabled service attempt delay out
  enabled="$(gcloud services list --enabled --project "$GCP_PROJECT" --format='value(config.name)')"
  for service in "$@"; do
    if grep -Fxq "$service" <<<"$enabled"; then
      continue
    fi
    delay="${SERVICE_RETRY_DELAY:-20}"
    for attempt in 1 2 3 4 5 6; do
      if out="$(gcloud services enable "$service" --project "$GCP_PROJECT" 2>&1)"; then
        break
      fi
      if [ "$attempt" = 6 ] || ! grep -q 'RESOURCE_EXHAUSTED\|status 429' <<<"$out"; then
        echo "$out" >&2
        return 1
      fi
      echo "Service Usage rate limit hit enabling ${service}; retrying in ${delay}s." >&2
      sleep "$delay"
      delay=$((delay * 2))
    done
  done
}
enable_services serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
  iam.googleapis.com cloudbilling.googleapis.com secretmanager.googleapis.com

if ! gcloud storage buckets describe "gs://${BUCKET}" --project "$GCP_PROJECT" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET}" --project "$GCP_PROJECT" \
    --location "$REGION" --uniform-bucket-level-access
  gcloud storage buckets update "gs://${BUCKET}" --versioning
fi

# Cloud Shell does not ship Terraform and has no sudo for apt, so without one on the PATH a
# release zip is fetched into ~/.local/share/triage-terraform and checked against HashiCorp's
# SHA256SUMS before use. The pinned version satisfies required_version in versions.tf.
TERRAFORM_VERSION=1.9.8
# Cloud Shell's command-not-found hook can print its apt hint and still exit 0, so "terraform
# exists" means that it reports its version, not that the name resolves.
if ! terraform version 2>/dev/null | grep -q '^Terraform v'; then
  TF_DIR="${HOME}/.local/share/triage-terraform/${TERRAFORM_VERSION}"
  if [ ! -x "${TF_DIR}/terraform" ]; then
    case "$(uname -m)" in
      x86_64) TF_ARCH=amd64 ;;
      aarch64 | arm64) TF_ARCH=arm64 ;;
      *)
        echo "No Terraform release for $(uname -m); install terraform and run again." >&2
        exit 1
        ;;
    esac
    # Checked before the download, so a computer without unzip fetches nothing it cannot unpack.
    if ! command -v unzip >/dev/null 2>&1; then
      echo "Fetching Terraform needs unzip; install unzip or terraform and run again." >&2
      exit 1
    fi
    TF_ZIP="terraform_${TERRAFORM_VERSION}_linux_${TF_ARCH}.zip"
    TF_URL="https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}"
    TF_TMP="$(mktemp -d)"
    # set -e exits at any failed step, a failed curl included, so only an exit trap removes the
    # download folder on every path.
    trap 'rm -rf "$TF_TMP"' EXIT
    echo "Fetching Terraform ${TERRAFORM_VERSION} into ${TF_DIR}"
    curl -sS --fail -o "${TF_TMP}/${TF_ZIP}" "${TF_URL}/${TF_ZIP}"
    curl -sS --fail -o "${TF_TMP}/SHA256SUMS" "${TF_URL}/terraform_${TERRAFORM_VERSION}_SHA256SUMS"
    (cd "$TF_TMP" && grep -F " ${TF_ZIP}" SHA256SUMS | sha256sum -c - >/dev/null) || {
      echo "The Terraform download did not match HashiCorp's checksum; nothing was installed." >&2
      exit 1
    }
    mkdir -p "$TF_DIR"
    unzip -qo "${TF_TMP}/${TF_ZIP}" terraform -d "$TF_DIR"
  fi
  export PATH="${TF_DIR}:${PATH}"
fi

terraform init -input=false -reconfigure \
  -backend-config="bucket=${BUCKET}" -backend-config="prefix=triage-copilot"
# On a new project, Eventarc grants its own service agent a role on first use; if the apply
# stops at the billing stop trigger with a permission error, run this script again.
terraform apply \
  -var "project_id=${GCP_PROJECT}" -var "region=${REGION}" -var "github_repo=${GITHUB_REPO}" \
  -var "billing_account_id=${BILLING_ACCOUNT}" -var "alert_email=${ALERT_EMAIL}" \
  -var "billing_stop_amount=${BILLING_STOP_AMOUNT}"
PLACEHOLDER_VERSION="$(terraform output -raw gemini_placeholder_version 2>/dev/null || true)"
if [ -z "$PLACEHOLDER_VERSION" ]; then
  echo "Terraform did not apply: its state has no Gemini key placeholder. Run again." >&2
  exit 1
fi

# Cloud Run's spend cap pauses the service until the next month once its cost at list price,
# before free-tier credits, reaches the cap; the free tier is worth more than the default cap.
# The Terraform Google provider cannot set a spend cap, so the Budget API is called directly.
CAP_NAME="Triage Copilot Cloud Run spend cap"
BUDGETS="$(gcloud billing budgets list --billing-account "$BILLING_ACCOUNT" \
  --billing-project "$GCP_PROJECT" --format='value(displayName)')"
if grep -Fxq "$CAP_NAME" <<<"$BUDGETS"; then
  echo "The Cloud Run spend cap exists; change its amount in the console's Budgets & alerts."
else
  read -r CAP_UNITS CAP_NANOS < <(awk -v a="$CLOUD_RUN_CAP" \
    'BEGIN { u = int(a); printf "%d %d\n", u, int((a - u) * 1e9 + 0.5) }')
  body="$(
    cat <<JSON
{
  "displayName": "${CAP_NAME}",
  "budgetFilter": {
    "projects": ["projects/${GCP_PROJECT}"],
    "services": ["services/152E-C115-5142"],
    "creditTypesTreatment": "EXCLUDE_ALL_CREDITS",
    "calendarPeriod": "MONTH"
  },
  "amount": {"specifiedAmount": {"units": "${CAP_UNITS}", "nanos": ${CAP_NANOS}}},
  "thresholdRules": [
    {"thresholdPercent": 0.5}, {"thresholdPercent": 0.8}, {"thresholdPercent": 1.0}
  ],
  "notificationsRule": {"enableProjectLevelRecipients": true},
  "spendCap": {"inputState": "CONFIGURED"}
}
JSON
  )"
  # The access token goes in through standard input, so it never shows in the process list.
  # The request goes in through a pipe, not a file, so no exit, a failed call included, leaves
  # the project and billing account ids on disk.
  printf 'Authorization: Bearer %s\n' "$(gcloud auth print-access-token)" |
    curl -sS --fail-with-body -X POST -H @- \
      -H "x-goog-user-project: ${GCP_PROJECT}" \
      -H "Content-Type: application/json; charset=utf-8" \
      --data-binary @<(printf '%s\n' "$body") \
      "https://billingbudgets.googleapis.com/v1/billingAccounts/${BILLING_ACCOUNT}/budgets" \
      >/dev/null
  echo "Set a Cloud Run spend cap of ${CLOUD_RUN_CAP} ${CURRENCY} a month."
fi

read -r -p "Store a Gemini API key now (from a project without billing)? [y/N] " answer
if [ "${answer}" = "y" ]; then
  read -r -s -p "Gemini API key (hidden): " key
  echo
  if ! gcloud secrets describe gemini-api-key --project "$GCP_PROJECT" >/dev/null 2>&1; then
    gcloud secrets create gemini-api-key --project "$GCP_PROJECT" --replication-policy=automatic
  fi
  NEW_VERSION="$(printf '%s' "$key" | gcloud secrets versions add gemini-api-key \
    --project "$GCP_PROJECT" --data-file=- --format='value(name)')"
  unset key
  # Secret Manager stores six active versions for free. Older keys are destroyed; the
  # placeholder stays, since Terraform would add it again as the latest version.
  KEEP=("${NEW_VERSION##*/}" "$PLACEHOLDER_VERSION")
  for version in $(gcloud secrets versions list gemini-api-key --project "$GCP_PROJECT" \
    --filter='state!=DESTROYED' --format='value(name)'); do
    version="${version##*/}"
    if [ "$version" != "${KEEP[0]}" ] && [ "$version" != "${KEEP[1]}" ]; then
      gcloud secrets versions destroy "$version" --secret gemini-api-key \
        --project "$GCP_PROJECT" --quiet
    fi
  done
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
