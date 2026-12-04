#!/usr/bin/env bash
set -euo pipefail
image=${1:?Usage: scripts/deploy.sh IMAGE}
cd "$(dirname "$0")/.."
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp -R k8s "$stage/base"
python3 - "$image" "$stage/kustomization.yaml" <<'PY'
import json
import sys

image, path = sys.argv[1:]
if "@" in image:
    name, digest = image.rsplit("@", 1)
    replacement = {"newName": name, "digest": digest}
else:
    name, tag = image.rsplit(":", 1)
    replacement = {"newName": name, "newTag": tag}
with open(path, "w") as output:
    json.dump({"apiVersion": "kustomize.config.k8s.io/v1beta1",
               "kind": "Kustomization", "resources": ["base"],
               "images": [{"name": "devops-mini", **replacement}]}, output)
PY
kubectl apply -k "$stage"
for workload in task-store api prometheus; do
  kubectl -n devops-mini rollout status "deployment/$workload" --timeout=180s
done
