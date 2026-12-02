#!/usr/bin/env bash
# Runs the tests on Kubernetes, in a local kind cluster (Kubernetes in Docker). CI runs this same script.
#
#   scripts/k8s_test.sh                        # needs Docker, kind, kubectl and Helm
#   kind delete cluster --name qa              # remove the cluster afterwards
#
# On any other cluster (EKS, GKE, AKS: scripts/cluster.sh sets these up), point it at the cluster and a registry:
#
#   KUBE_CONTEXT=<context> IMAGE_REGISTRY=<registry/prefix> scripts/k8s_test.sh
#
# It then builds the images for IMAGE_PLATFORM (default linux/amd64, the nodes' CPU, not your laptop's), pushes
# them to the registry with a new tag, and deploys the chart with those images instead of the local ones.
#
# Steps: create the cluster (if missing), build the two images from the Dockerfile and load them into it, store
# new API keys in a Secret, and deploy the Helm chart (charts/mock-payments): the API and the inference service (two
# replicas). Then `helm test` runs three test pods one after the other: the API + UI + gRPC tests; the chaos tests,
# which stop an inference pod under load; and the rolling-upgrade tests, which release a new version and a broken one
# under load. Streams each pod's output and exits non-zero if any fails.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER="${CLUSTER:-qa}"
KUBE_CONTEXT="${KUBE_CONTEXT:-kind-$CLUSTER}"
REGISTRY="${IMAGE_REGISTRY:-}"
k() { kubectl --context "$KUBE_CONTEXT" "$@"; }      # only ever this cluster, never your current kubectl context
h() { helm --kube-context "$KUBE_CONTEXT" "$@"; }    # the same for Helm

if [ -z "$REGISTRY" ]; then
  if ! kind get clusters | grep -qx "$CLUSTER"; then
    kind create cluster --name "$CLUSTER" --wait 120s
  fi
  echo "--- building and loading the images"
  docker build --target api -t qa-api:local .
  docker build --target tests -t qa-tests:local .
  kind load docker-image qa-api:local qa-tests:local --name "$CLUSTER"
else
  tag="${IMAGE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || echo dev)-$(date +%Y%m%d%H%M%S)}"   # new every run
  API_IMAGE="$REGISTRY/qa-api:$tag"
  TESTS_IMAGE="$REGISTRY/qa-tests:$tag"
  echo "--- building and pushing the images to $REGISTRY ($tag, ${IMAGE_PLATFORM:-linux/amd64})"
  docker buildx build --platform "${IMAGE_PLATFORM:-linux/amd64}" --target api -t "$API_IMAGE" --push .
  docker buildx build --platform "${IMAGE_PLATFORM:-linux/amd64}" --target tests -t "$TESTS_IMAGE" --push .
fi

echo "--- namespace and API keys"
k create namespace qa --dry-run=client -o yaml | k apply -f -
# new keys for every run unless API_KEY / ADMIN_API_KEY are set; the API and the tests both read this Secret
api_key="${API_KEY:-$(openssl rand -hex 24)}"
admin_key="${ADMIN_API_KEY:-$(openssl rand -hex 24)}"
if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::add-mask::$api_key"; echo "::add-mask::$admin_key"; fi
k -n qa create secret generic api-keys --from-literal=API_KEY="$api_key" --from-literal=ADMIN_API_KEY="$admin_key" \
  --dry-run=client -o yaml | k apply -f -

# Objects from before the Helm chart, made with kubectl apply: Helm refuses to take over objects it didn't create.
if k -n qa get deployment api >/dev/null 2>&1 &&
   [ "$(k -n qa get deployment api -o jsonpath='{.metadata.labels.app\.kubernetes\.io/managed-by}')" != Helm ]; then
  echo "--- removing the objects deployed before the Helm chart"
  k -n qa delete deployment/api deployment/inference service/api service/inference job/tests job/chaos job/upgrade \
    serviceaccount/chaos serviceaccount/upgrade role/chaos role/upgrade rolebinding/chaos rolebinding/upgrade \
    --ignore-not-found
fi

echo "--- deploying the chart (charts/mock-payments)"
values=(--set restartToken="$(date +%s)")            # new pods every run: a rebuilt image and new keys are picked up
if [ -n "$REGISTRY" ]; then                          # the pushed images, pulled by the nodes
  values+=(--set images.api="$API_IMAGE" --set images.tests="$TESTS_IMAGE" --set images.pullPolicy=IfNotPresent)
fi
helm lint --strict charts/mock-payments "${values[@]}"
# --wait: until the API and inference pods are ready. --force-conflicts: the upgrade tests change the inference
# Deployment themselves, so on a second run the chart takes those fields back instead of failing on the conflict.
h upgrade --install mock-payments charts/mock-payments --namespace qa "${values[@]}" --wait --timeout 5m --force-conflicts

# run_test NAME: runs that test pod with `helm test`, streams its output, and returns 0 if it passed
run_test() {
  local name=$1 status=0 out
  out=$(mktemp)
  k -n qa delete pod "$name" --ignore-not-found --wait=true >/dev/null   # the last run's pod, kept for its logs
  h test mock-payments --namespace qa --filter "name=$name" --timeout 15m >"$out" 2>&1 &
  local helm_pid=$!
  for _ in $(seq 1 150); do                          # wait for the new pod to start, then stream its output
    case "$(k -n qa get pod "$name" -o jsonpath='{.status.phase}' 2>/dev/null || true)" in
      Running|Succeeded|Failed) break ;;
    esac
    sleep 2
  done
  k -n qa logs -f "pod/$name" || true
  wait "$helm_pid" || status=$?
  cat "$out"; rm -f "$out"
  return "$status"
}

echo "--- running the API + UI + gRPC tests"
if ! run_test tests; then
  echo "--- tests failed on Kubernetes"; k -n qa logs deployment/api --tail=50 || true; exit 1
fi
echo "--- tests passed on Kubernetes"

echo "--- chaos: stopping an inference pod under load"
summarize() {                                        # the measurements on the CI run's summary page
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    k -n qa logs "pod/$1" | awk '/^## / {print ""; print; print ""; next} /^\|/' >> "$GITHUB_STEP_SUMMARY" || true
  fi
}
status=0
run_test chaos || status=$?
summarize chaos
if [ "$status" -ne 0 ]; then echo "--- chaos tests failed"; exit 1; fi
echo "--- chaos tests passed: the inference service kept answering"

echo "--- rolling upgrade: a new version under load, then a broken one"
status=0
run_test upgrade || status=$?
summarize upgrade
if [ "$status" -ne 0 ]; then echo "--- upgrade tests failed"; exit 1; fi
echo "--- upgrade tests passed: new versions roll out, and broken ones never reach a user"
