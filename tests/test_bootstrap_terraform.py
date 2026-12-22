"""infra/bootstrap.sh fetches a checksum-verified Terraform when Cloud Shell has none.

Source: the captain's Cloud Shell run stopped at `terraform init` with the apt install hint,
and a rerun after that partial run (services on, state bucket made) must carry on.
"""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "infra" / "bootstrap.sh"
VERSION = "1.9.8"
ZIP = f"terraform_{VERSION}_linux_amd64.zip"
# The script runs with the stubs and these directories as its PATH, so unzip is looked up here,
# not on the PATH pytest runs with.
SYSTEM_PATH = "/usr/bin:/bin:/sbin"
# bootstrap.sh checks for unzip before it downloads anything, so every run that reaches the
# download needs it.
needs_unzip = pytest.mark.skipif(
    shutil.which("unzip", path=SYSTEM_PATH) is None, reason="unzip is not installed"
)

# `buckets describe` answers per $BUCKET_EXISTS; every call is logged.
GCLOUD = """#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/calls"
case "$1 $2" in
  "billing accounts") echo USD ;;
  "services list") printf '%s\\n' serviceusage.googleapis.com cloudresourcemanager.googleapis.com \
    iam.googleapis.com cloudbilling.googleapis.com ;;
  "storage buckets") [ "$3" = describe ] && [ "$BUCKET_EXISTS" = 1 ] || [ "$3" != describe ] ;;
esac
"""

# Serves $SERVE_DIR/<file name of the URL> and logs the URL.
CURL = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift ;; http*) url="$1" ;; esac
  shift
done
echo "$url" >> "$STUB_DIR/urls"
cp "$SERVE_DIR/${url##*/}" "$out"
"""

# Logs each file it is asked to write, then fails as curl --fail does on an HTTP error.
OFFLINE_CURL = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do
  [ "$1" = -o ] && echo "$2" >> "$STUB_DIR/outputs"
  shift
done
exit 22
"""


def run(
    tmp_path,
    tamper=False,
    bucket_exists=True,
    with_terraform=False,
    path=SYSTEM_PATH,
    offline=False,
):
    bindir = tmp_path / "bin"
    serve = tmp_path / "serve"
    home = tmp_path / "home"
    for d in (bindir, serve, home, tmp_path / "tmp"):
        d.mkdir()
    scripts = {
        "gcloud": GCLOUD,
        "curl": OFFLINE_CURL if offline else CURL,
        "uname": "#!/usr/bin/env bash\necho x86_64\n",
        "sleep": "#!/usr/bin/env bash\n",
    }
    if offline:
        # The download fails before unzip would run, so a stand-in that only passes the unzip
        # check lets the run reach the download on a computer without unzip.
        scripts["unzip"] = "#!/usr/bin/env bash\necho unzip ran >&2\nexit 1\n"
    if with_terraform:
        scripts["terraform"] = (
            '#!/usr/bin/env bash\n[ "$1" = version ] && echo "Terraform v1.9.8" && exit 0\n'
            'echo system >> "$STUB_DIR/tf"\nexit 42\n'
        )
    for name, body in scripts.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    with zipfile.ZipFile(serve / ZIP, "w") as z:
        info = zipfile.ZipInfo("terraform")
        info.external_attr = (stat.S_IFREG | 0o755) << 16
        z.writestr(info, '#!/usr/bin/env bash\necho fetched >> "$STUB_DIR/tf"\nexit 42\n')
    digest = hashlib.sha256((serve / ZIP).read_bytes()).hexdigest()
    if tamper:
        digest = "0" * 64
    (serve / f"terraform_{VERSION}_SHA256SUMS").write_text(f"{digest}  {ZIP}\n")
    env = {
        **os.environ,
        "PATH": f"{bindir}:{path}",
        "HOME": str(home),
        "TMPDIR": str(tmp_path / "tmp"),
        "STUB_DIR": str(tmp_path),
        "SERVE_DIR": str(serve),
        "BUCKET_EXISTS": "1" if bucket_exists else "0",
        "GCP_PROJECT": "triage-copilot-demo",
        "BILLING_ACCOUNT": "013353-E4B0CB-77C3EF",
        "ALERT_EMAIL": "me@example.com",
        "GITHUB_REPO": "owner/repo",
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, cwd=tmp_path
    )
    tf = tmp_path / "tf"
    return result, tf.read_text().split() if tf.exists() else [], home


@needs_unzip
def test_fetches_verified_terraform_into_home_when_missing(tmp_path):
    result, ran, home = run(tmp_path)
    assert result.returncode == 42, result.stderr  # the fetched terraform ran at init
    assert ran == ["fetched"]
    assert (home / ".local/share/triage-terraform" / VERSION / "terraform").exists()


def test_uses_terraform_already_installed(tmp_path):
    result, ran, home = run(tmp_path, with_terraform=True)
    assert result.returncode == 42
    assert ran == ["system"]
    assert not (tmp_path / "urls").exists()
    assert not (home / ".local").exists()


@needs_unzip
def test_rejects_a_download_that_fails_the_checksum(tmp_path):
    result, ran, home = run(tmp_path, tamper=True)
    assert result.returncode == 1
    assert "checksum" in result.stderr
    assert ran == []
    assert not (home / ".local").exists()


def test_stops_before_fetching_when_unzip_is_missing(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    # Every command the script runs before its unzip check, linked so that unzip stays out of
    # reach even on a computer that has it.
    for name in ("bash", "dirname", "grep"):
        (tools / name).symlink_to(shutil.which(name, path=SYSTEM_PATH))
    result, ran, home = run(tmp_path, path=str(tools))
    assert result.returncode == 1, result.stderr
    assert "Fetching Terraform needs unzip" in result.stderr
    assert not (tmp_path / "urls").exists()
    assert ran == []
    assert not (home / ".local").exists()


# Source: a failed download left bootstrap.sh's mktemp folder in /tmp, one per test run that
# took that path.
def test_a_failed_download_leaves_no_temp_folder(tmp_path):
    result, _, _ = run(tmp_path, offline=True)
    assert result.returncode == 22, result.stderr
    (output,) = (tmp_path / "outputs").read_text().split()
    # The download folder was made in TMPDIR, so an empty TMPDIR means the script removed it.
    assert Path(output).parent.parent == tmp_path / "tmp"
    assert list((tmp_path / "tmp").iterdir()) == []


def test_rerun_with_existing_state_bucket_does_not_create_it(tmp_path):
    run(tmp_path, bucket_exists=True)
    calls = (tmp_path / "calls").read_text()
    assert "storage buckets describe" in calls
    assert "storage buckets create" not in calls


# Source: the captain's Cloud Shell run printed the terraform not-found hint twice (init and
# apply), went on to the Gemini key prompt, and failed on a secret that was never created.
HOOK_TERRAFORM = "#!/usr/bin/env bash\necho \"Command 'terraform' not found\" >&2\nexit 0\n"


def run_key_step(
    tmp_path, terraform, secret_exists, offline=False, budget_api=None, currency="USD", **extra_env
):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (tmp_path / "tmp").mkdir()
    # A Budget API stand-in means the spend cap is not set yet, so the script calls it.
    budgets = "" if budget_api else "Triage Copilot Cloud Run spend cap"
    gcloud = f"""#!/usr/bin/env bash
echo "$*" >> "{tmp_path}/calls"
case "$1 $2" in
  "billing accounts") echo {currency} ;;
  "services list") printf '%s\\n' serviceusage.googleapis.com cloudresourcemanager.googleapis.com \\
    iam.googleapis.com cloudbilling.googleapis.com ;;
  "billing budgets") echo "{budgets}" ;;
  "secrets describe") [ "{int(secret_exists)}" = 1 ] ;;
  "secrets versions") [ "$3" = add ] && echo projects/1/secrets/gemini-api-key/versions/2 ;;
esac
"""
    stubs = {
        "gcloud": gcloud,
        "terraform": terraform,
        "uname": "#!/usr/bin/env bash\necho x86_64\n",
    }
    if offline:
        stubs["curl"] = "#!/usr/bin/env bash\nexit 22\n"
    if budget_api:
        stubs["curl"] = budget_api
    for name, body in stubs.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bindir}:{SYSTEM_PATH}",
        "HOME": str(tmp_path / "home"),
        "TMPDIR": str(tmp_path / "tmp"),
        "STUB_DIR": str(tmp_path),
        "GCP_PROJECT": "triage-copilot-demo",
        "BILLING_ACCOUNT": "013353-E4B0CB-77C3EF",
        "ALERT_EMAIL": "me@example.com",
        "GITHUB_REPO": "owner/repo",
        **extra_env,
    }
    return subprocess.run(
        ["bash", str(SCRIPT)],
        env=env,
        input="y\nnot-a-real-key\n",
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )


WORKING_TERRAFORM = """#!/usr/bin/env bash
case "$1" in
  version) echo "Terraform v1.9.8" ;;
  output) echo placeholder-1 ;;
esac
"""


@needs_unzip
def test_a_terraform_that_only_prints_the_hint_is_not_used(tmp_path):
    result = run_key_step(tmp_path, HOOK_TERRAFORM, secret_exists=True, offline=True)
    assert result.returncode != 0
    assert "Fetching Terraform" in result.stdout


def test_stops_when_apply_left_no_state(tmp_path):
    silent = WORKING_TERRAFORM.replace("output) echo placeholder-1", "output) exit 1")
    result = run_key_step(tmp_path, silent, secret_exists=True)
    assert result.returncode == 1
    assert "did not apply" in result.stderr
    assert "versions add" not in (tmp_path / "calls").read_text()


def test_creates_the_secret_before_adding_a_version_when_missing(tmp_path):
    result = run_key_step(tmp_path, WORKING_TERRAFORM, secret_exists=False)
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "calls").read_text()
    assert calls.index("secrets create gemini-api-key") < calls.index("secrets versions add")


def test_does_not_recreate_an_existing_secret(tmp_path):
    run_key_step(tmp_path, WORKING_TERRAFORM, secret_exists=True)
    assert "secrets create" not in (tmp_path / "calls").read_text()


# Source: a Budget API call that failed under set -e left its request, which names the project
# and billing account, in a mktemp file in the temp directory.
@pytest.mark.parametrize("curl_exit", [0, 22])
def test_the_spend_cap_call_leaves_no_request_file(tmp_path, curl_exit):
    # Takes the token header from standard input as curl -H @- does, keeps the request it was
    # given, then succeeds or fails as curl --fail-with-body does on an HTTP 403.
    budget_api = f"""#!/usr/bin/env bash
cat >/dev/null
for arg in "$@"; do
  case "$arg" in @-) ;; @*) cat "${{arg#@}}" > "$STUB_DIR/request.json" ;; esac
done
exit {curl_exit}
"""
    result = run_key_step(tmp_path, WORKING_TERRAFORM, secret_exists=True, budget_api=budget_api)
    assert result.returncode == curl_exit, result.stderr
    assert ("Set a Cloud Run spend cap" in result.stdout) == (curl_exit == 0)
    request = json.loads((tmp_path / "request.json").read_text())
    assert request["budgetFilter"]["projects"] == ["projects/triage-copilot-demo"]
    assert request["spendCap"] == {"inputState": "CONFIGURED"}
    assert list((tmp_path / "tmp").iterdir()) == []


# Source: the demo's billing account is billed in Mexican pesos, so the billing stop's default of
# 0.01 meant MX$0.01 (about US$0.0005) and the first visits from another continent turned the demo
# off. The stop is now stated in the account's currency, like the Cloud Run cap.
LOGGING_TERRAFORM = WORKING_TERRAFORM.replace(
    'case "$1" in', 'echo "$*" >> "$STUB_LOG"\ncase "$1" in', 1
)


def applied_stop(tmp_path, currency, **env):
    result = run_key_step(
        tmp_path, LOGGING_TERRAFORM, True, currency=currency, STUB_LOG=str(tmp_path / "tf"), **env
    )
    log = (tmp_path / "tf").read_text() if (tmp_path / "tf").exists() else ""
    return result, log


def test_a_peso_account_must_state_its_billing_stop(tmp_path):
    result, log = applied_stop(tmp_path, "MXN", CLOUD_RUN_CAP="9.00")
    assert result.returncode == 1
    assert "BILLING_STOP_AMOUNT" in result.stderr
    assert "apply" not in log


def test_the_stated_billing_stop_reaches_terraform(tmp_path):
    result, log = applied_stop(tmp_path, "MXN", CLOUD_RUN_CAP="9.00", BILLING_STOP_AMOUNT="0.20")
    assert result.returncode == 0, result.stderr
    assert "billing_stop_amount=0.20" in log


def test_a_dollar_account_stops_at_one_cent_without_being_told(tmp_path):
    result, log = applied_stop(tmp_path, "USD")
    assert result.returncode == 0, result.stderr
    assert "billing_stop_amount=0.01" in log


def test_a_zero_billing_stop_is_refused(tmp_path):
    result, log = applied_stop(tmp_path, "USD", BILLING_STOP_AMOUNT="0.00")
    assert result.returncode == 1
    assert "apply" not in log
