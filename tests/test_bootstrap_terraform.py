"""infra/bootstrap.sh fetches a checksum-verified Terraform when Cloud Shell has none.

Source: the captain's Cloud Shell run stopped at `terraform init` with the apt install hint,
and a rerun after that partial run (services on, state bucket made) must carry on.
"""

import hashlib
import os
import stat
import subprocess
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "infra" / "bootstrap.sh"
VERSION = "1.9.8"
ZIP = f"terraform_{VERSION}_linux_amd64.zip"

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


def run(tmp_path, tamper=False, bucket_exists=True, with_terraform=False):
    bindir = tmp_path / "bin"
    serve = tmp_path / "serve"
    home = tmp_path / "home"
    for d in (bindir, serve, home):
        d.mkdir()
    scripts = {
        "gcloud": GCLOUD,
        "curl": CURL,
        "uname": '#!/usr/bin/env bash\necho x86_64\n',
        "sleep": "#!/usr/bin/env bash\n",
    }
    if with_terraform:
        scripts["terraform"] = "#!/usr/bin/env bash\necho system >> \"$STUB_DIR/tf\"\nexit 42\n"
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
        "PATH": f"{bindir}:/usr/bin:/bin:/sbin",
        "HOME": str(home),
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


def test_rejects_a_download_that_fails_the_checksum(tmp_path):
    result, ran, home = run(tmp_path, tamper=True)
    assert result.returncode == 1
    assert "checksum" in result.stderr
    assert ran == []
    assert not (home / ".local").exists()


def test_rerun_with_existing_state_bucket_does_not_create_it(tmp_path):
    run(tmp_path, bucket_exists=True)
    calls = (tmp_path / "calls").read_text()
    assert "storage buckets describe" in calls
    assert "storage buckets create" not in calls
