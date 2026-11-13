#!/usr/bin/env bash
# Deploy the shared platform (infra/main.bicep), then every feature's infra/<feature>.bicep with its outputs, then the
# code. The CI pipeline runs this after the tests pass:  infra/deploy.sh <resource group> <dev|test|prod>
set -euo pipefail
group="$1"; environment="${2:-dev}"
here="$(cd "$(dirname "$0")" && pwd)"

outputs="$(az deployment group create -g "$group" -f "$here/main.bicep" -p environment="$environment" --query properties.outputs -o json)"
value() { python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]]["value"])' "$1" <<<"$outputs"; }

for module in "$here"/*.bicep; do
  [ "$(basename "$module")" = main.bicep ] && continue
  az deployment group create -g "$group" -f "$module" -p \
    serviceBusNamespaceName="$(value serviceBusNamespaceName)" \
    cosmosAccountName="$(value cosmosAccountName)" databaseName="$(value databaseName)" \
    storageAccountName="$(value storageAccountName)" >/dev/null
done

(cd "$here/.." && func azure functionapp publish "$(value functionAppName)" --python)
