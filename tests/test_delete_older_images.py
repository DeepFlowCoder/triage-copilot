"""infra/delete_older_images.sh leaves only the deployed image in Artifact Registry.

Source: the first deploy that reached this step failed on `gcloud artifacts docker images
delete` with 'manifest is referenced by parent manifests: failed precondition manifest has
referenced parents', because docker build pushes an image index whose image and attestation
manifests are listed as untagged versions, children before their index.
"""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "infra" / "delete_older_images.sh"
REPO = "us-central1-docker.pkg.dev/triage-copilot-demo/triage-copilot/app"
REFERENCED = (
    "ERROR: (gcloud.artifacts.docker.images.delete) manifest is referenced by parent "
    "manifests: failed precondition manifest has referenced parents: app/manifests/"
)

# A stand-in for Artifact Registry: $STUB_DIR/registry/<digest> holds each manifest, `order`
# the listing order and tag-<tag> the digest a tag points at. Like the real one it refuses to
# delete a manifest another one lists; with $CASCADE=1 deleting an index also deletes its
# children. Every call is logged.
GCLOUD = """#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/calls"
reg="$STUB_DIR/registry"
case "$1 $2 $3 $4" in
  "artifacts docker images describe") cat "$reg/tag-${5##*:}" ;;
  "artifacts docker images list")
    [ "${LIST_FAILS:-0}" = 1 ] && { echo "ERROR: PERMISSION_DENIED" >&2; exit 1; }
    while read -r d; do [ -f "$reg/$d" ] && echo "$d"; done < "$reg/order"
    ;;
  "artifacts docker images delete")
    [ "${DELETE_FAILS:-0}" = 1 ] && { echo "ERROR: PERMISSION_DENIED" >&2; exit 1; }
    d="${5##*@}"
    for f in "$reg"/sha256:*; do
      if [ "$f" != "$reg/$d" ] && grep -q "\\"$d\\"" "$f"; then
        echo "$REFERENCED${f##*/}" >&2
        exit 1
      fi
    done
    if [ "${CASCADE:-0}" = 1 ]; then
      for child in $(grep -o 'sha256:[0-9a-f]*' "$reg/$d"); do rm -f "$reg/$child"; done
    fi
    rm "$reg/$d"
    ;;
esac
"""

# `docker buildx imagetools inspect --raw <repo>@<digest>` prints the stored manifest.
DOCKER = """#!/usr/bin/env bash
ref="${@: -1}"
cat "$STUB_DIR/registry/${ref##*@}"
"""


def digest(name):
    return "sha256:" + hashlib.sha256(name.encode()).hexdigest()


def pushed_index(commit):
    """What docker build pushes for a commit: an index, its image and its attestation."""
    image, attestation = digest(f"{commit}-image"), digest(f"{commit}-attestation")
    index = {
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [{"digest": image}, {"digest": attestation}],
    }
    return digest(f"{commit}-index"), index, [image, attestation]


def write_registry(tmp_path, pushes):
    """pushes: (tag, top digest, its manifest, its children); children list before their top."""
    reg = tmp_path / "registry"
    reg.mkdir()
    order = []
    for tag, top, manifest, children in pushes:
        (reg / f"tag-{tag}").write_text(top + "\n")
        (reg / top).write_text(json.dumps(manifest))
        for child in children:
            (reg / child).write_text(
                json.dumps({"mediaType": "application/vnd.oci.image.manifest.v1+json"})
            )
        order += [*children, top]
    (reg / "order").write_text("\n".join(order) + "\n")


def run(tmp_path, deployed, **env):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {"gcloud": GCLOUD, "docker": DOCKER}.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    result = subprocess.run(
        ["bash", str(SCRIPT), f"{REPO}:{deployed}"],
        env={
            **os.environ,
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "STUB_DIR": str(tmp_path),
            "REFERENCED": REFERENCED,
            **env,
        },
        capture_output=True,
        text=True,
    )
    left = {p.name for p in (tmp_path / "registry").glob("sha256:*")}
    calls = (tmp_path / "calls").read_text().splitlines()
    deletes = [
        c.split("@")[1].split()[0] for c in calls if c.startswith("artifacts docker images delete")
    ]
    return result, left, deletes


@pytest.mark.parametrize("cascade", ["0", "1"], ids=["children-stay", "children-cascade"])
def test_leaves_only_the_deployed_index_and_its_children(tmp_path, cascade):
    # The registry as the next deploy finds it: the first deploy's image, the image of the deploy
    # whose cleanup failed, and the new one.
    write_registry(tmp_path, [(c, *pushed_index(c)) for c in ("first", "failed", "new")])

    result, left, deletes = run(tmp_path, "new", CASCADE=cascade)

    assert result.returncode == 0, result.stderr
    new_index, _, new_children = pushed_index("new")
    assert left == {new_index, *new_children}
    assert not set(deletes) & left
    for commit in ("first", "failed"):
        index, _, children = pushed_index(commit)
        assert all(deletes.index(index) < deletes.index(c) for c in children if c in deletes)


def test_leaves_only_the_deployed_image_when_images_are_single_manifests(tmp_path):
    plain = {"mediaType": "application/vnd.oci.image.manifest.v1+json"}
    write_registry(tmp_path, [(tag, digest(tag), plain, []) for tag in ("old", "older", "new")])

    result, left, deletes = run(tmp_path, "new")

    assert result.returncode == 0, result.stderr
    assert left == {digest("new")}
    assert sorted(deletes) == sorted([digest("old"), digest("older")])


def test_a_failed_delete_fails_the_step(tmp_path):
    write_registry(tmp_path, [(c, *pushed_index(c)) for c in ("old", "new")])

    result, left, _ = run(tmp_path, "new", DELETE_FAILS="1")

    assert result.returncode != 0
    assert "PERMISSION_DENIED" in result.stderr
    assert digest("old-index") in left


def test_a_failed_listing_fails_the_step_instead_of_deleting_nothing(tmp_path):
    write_registry(tmp_path, [(c, *pushed_index(c)) for c in ("old", "new")])

    result, _, deletes = run(tmp_path, "new", LIST_FAILS="1")

    assert result.returncode != 0
    assert deletes == []
