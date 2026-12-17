"""infra/bootstrap.sh enables services one at a time and survives the Service Usage 429.

Source: the captain's Cloud Shell run failed with `serviceusage.googleapis.com` 429 'Mutate
requests per minute' on the batched `gcloud services enable`.
"""

import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "infra" / "bootstrap.sh"
SERVICES = [
    "serviceusage.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com",
    "cloudbilling.googleapis.com",
    "secretmanager.googleapis.com",
]
RATE_LIMIT = (
    "ERROR: (gcloud.services.enable) HttpError ... status 429 ... "
    "Quota exceeded for quota metric 'Mutate requests' ... RESOURCE_EXHAUSTED"
)

# Answers `terraform version` like the real one, then fails at init.
TERRAFORM = (
    '#!/usr/bin/env bash\n[ "$1" = version ] && echo "Terraform v1.9.8" && exit 0\nexit 42\n'
)

# `billing accounts describe` answers USD; `services list` prints $ENABLED; `services enable X`
# fails with $FAIL_<n> times (counted in a file per service) before succeeding. Every call is
# logged. The script stops at `terraform init`, after the step under test.
GCLOUD = """#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/calls"
case "$1 $2" in
  "billing accounts") echo USD ;;
  "services list") printf '%s\\n' $ENABLED ;;
  "services enable")
    count_file="$STUB_DIR/count-$3"
    n=$(cat "$count_file" 2>/dev/null || echo 0)
    echo $((n + 1)) > "$count_file"
    if [ "$n" -lt "${FAILURES:-0}" ]; then echo "$STUB_ERROR" >&2; exit 1; fi
    ;;
esac
"""


def run(tmp_path, enabled="", failures=0, error=RATE_LIMIT):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {
        "gcloud": GCLOUD,
        "terraform": TERRAFORM,
        "sleep": '#!/usr/bin/env bash\necho "$1" >> "$STUB_DIR/sleeps"\n',
    }.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(bindir.joinpath(name).stat().st_mode | stat.S_IXUSR)
    # The state bucket check must pass so the script reaches terraform.
    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "GCP_PROJECT": "triage-copilot-demo",
        "BILLING_ACCOUNT": "013353-E4B0CB-77C3EF",
        "ALERT_EMAIL": "me@example.com",
        "GITHUB_REPO": "owner/repo",
        "ENABLED": enabled,
        "FAILURES": str(failures),
        "STUB_ERROR": error,
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, cwd=tmp_path
    )
    calls = (tmp_path / "calls").read_text().splitlines()
    enables = [c.split()[2] for c in calls if c.startswith("services enable")]
    sleeps_file = tmp_path / "sleeps"
    sleeps = sleeps_file.read_text().split() if sleeps_file.exists() else []
    return result, enables, sleeps


def test_enables_each_service_in_its_own_call(tmp_path):
    result, enables, _ = run(tmp_path)
    assert result.returncode == 42  # reached terraform, so the enable step passed
    assert enables == SERVICES


def test_skips_services_already_enabled(tmp_path):
    already = ["iam.googleapis.com", "cloudbilling.googleapis.com"]
    _, enables, _ = run(tmp_path, enabled=" ".join(already))
    assert enables == [service for service in SERVICES if service not in already]


def test_retries_a_429_with_doubling_waits(tmp_path):
    result, enables, sleeps = run(tmp_path, failures=3)
    assert result.returncode == 42
    assert enables.count("serviceusage.googleapis.com") == 4
    assert sleeps[:3] == ["20", "40", "80"]


def test_other_errors_fail_at_once(tmp_path):
    result, enables, sleeps = run(tmp_path, failures=1, error="ERROR: PERMISSION_DENIED")
    assert result.returncode == 1
    assert "PERMISSION_DENIED" in result.stderr
    assert enables == ["serviceusage.googleapis.com"]
    assert sleeps == []


def test_gives_up_after_six_rate_limited_attempts(tmp_path):
    result, enables, _ = run(tmp_path, failures=99)
    assert result.returncode == 1
    assert enables == ["serviceusage.googleapis.com"] * 6
