#!/usr/bin/env bash
# Loads the plugin with the deployed settings, inside the server image it runs in.
set -euo pipefail
cd "$(dirname "$0")"

values='select(.kind == "HelmRelease") | .spec.values'
rendered=$(kubectl kustomize controllers/home)
image=$(yq -N "${values} | .controllers.omnigent.containers.app.image | .repository + \":\" + .tag" <<< "${rendered}")
config=$(yq -N "${values} | .configMaps.config.data[\"config.yaml\"]" <<< "${rendered}")

plugin=${PWD}/controllers/home/plugin
docker run --rm --network none --entrypoint python \
  --env PYTHONPATH=/plugins --env OMNIGENT_MACHINE_SUB=machine --env CONFIG="${config}" \
  --volume "${plugin}/openshell_home.py:/build/omnigent/community/sandbox/openshell_home.py:ro" \
  --volume "${plugin}/entry_points.txt:/plugins/openshell_home-1.dist-info/entry_points.txt:ro" \
  --volume "${plugin}/METADATA:/plugins/openshell_home-1.dist-info/METADATA:ro" \
  --volume "${PWD}/test_plugin.py:/test_plugin.py:ro" \
  "${image}" -B /test_plugin.py -v
