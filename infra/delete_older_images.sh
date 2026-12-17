#!/usr/bin/env bash
# Deletes every image in the app's Artifact Registry repository except the one just deployed,
# then lists what is left. The deploy workflow runs it once the new image passes its test:
#
#   infra/delete_older_images.sh us-central1-docker.pkg.dev/<project>/triage-copilot/app:<sha>
#
# Artifact Registry stores 0.5 GB a month for free, about one image. A serving revision keeps
# its own copy of its image.
#
# docker build pushes an image index, and the image and provenance attestation it lists appear
# as untagged versions of their own. Artifact Registry refuses to delete a manifest an index
# still lists, so the kept index's children stay and older indexes go before their children.
set -euo pipefail

image="$1"
repo="${image%:*}"

# The digests an image index lists, on one line; nothing for a single image.
children() {
  docker buildx imagetools inspect --raw "${repo}@$1" |
    python3 -c 'import json, sys; print(*(m["digest"] for m in json.load(sys.stdin).get("manifests", [])))'
}

list() {
  gcloud artifacts docker images list "$repo" --format='value(version)'
}

# The given digests that are neither the kept image nor one of its children.
older() {
  local digest
  for digest in "$@"; do
    case " $keep $keep_children " in
      *" $digest "*) ;;
      *) echo "$digest" ;;
    esac
  done
}

delete() {
  gcloud artifacts docker images delete "${repo}@$1" --delete-tags --quiet
}

keep="$(gcloud artifacts docker images describe "$image" --format='value(image_summary.digest)')"
keep_children="$(children "$keep")"

# Listings are assigned before use so that a failed gcloud call stops the script under set -e.
listed="$(list)"
for digest in $(older $listed); do
  kids="$(children "$digest")"
  if [ -n "$kids" ]; then
    delete "$digest"
  fi
done
# Listed again rather than reusing the first list, in case deleting an index took its children.
listed="$(list)"
for digest in $(older $listed); do
  delete "$digest"
done

listed="$(list)"
left="$(older $listed)"
if [ -n "$left" ]; then
  echo "Older images are still there:" $left >&2
  exit 1
fi
gcloud artifacts docker images list "$repo" --include-tags
