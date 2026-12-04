# QA Automation Framework

[![tests](https://github.com/ai-musician/qa-automation-framework/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ai-musician/qa-automation-framework/actions/workflows/tests.yml?query=branch%3Amain)

A test automation framework for a mock payments API, web UI and Android app (a demo product in this repository, not a
real service), with a mock LLM inference service for performance and reliability testing. Tests go through the
**REST API**, **gRPC**, the **web UI**, a **native Android app** (Appium), the **database**, and the system
**under load and failure** on Kubernetes.

- **Stack:** Python 3.12 · pytest · Playwright · Appium (Android, UiAutomator2) · Kotlin · gRPC/protobuf · Docker · Postgres · Kubernetes (kind) · Helm · GitHub Actions · AWS CloudFormation · Allure
- **Results:** 13 API defects found, each with a guarding test · chaos test: **0 failed replies** on graceful pod shutdown ·
  rolling upgrades (good and broken version) under load: **0 failed replies** · load tests gated on TP99 SLOs
- **Release gate:** CI is the pre-release regression gate. Every pull request and merge runs the full suite on Docker and
  Kubernetes, and a failing test turns the run red (see [CI/CD](#cicd-github-actions))

**Live results**, updated on every merge to main:

| | |
|---|---|
| **[QA dashboard](https://ai-musician.github.io/qa-automation-framework/)** | the run's status, quality KPIs against their goals, trends, latency against SLOs |
| **[Test report](https://ai-musician.github.io/qa-automation-framework/report/)** | every test with its steps and API calls (Allure) |
| **[CI runs](https://github.com/ai-musician/qa-automation-framework/actions/workflows/tests.yml?query=branch%3Amain)** | API + UI, performance, mobile on an Android emulator, Kubernetes with chaos tests, AWS QA environment, KPIs, publishing |

Also in the stack: pytest-xdist, fixtures, markers and parametrize · requests · Flask (the mock server) · Docker
Compose. The plan, scope and release sign-off checklist are in **[docs/TEST_PLAN.md](docs/TEST_PLAN.md)**. How to
triage the two most common pod failures, CrashLoopBackOff and OOMKilled, is in **[docs/K8S_RUNBOOK.md](docs/K8S_RUNBOOK.md)**.

**Related:** [rag-eval](https://github.com/ai-musician/rag-eval) is an LLM assistant that answers questions from this
repo's docs and the runbook. It comes with an evaluation harness that grades its answers against a reviewed golden set.

## What this demonstrates

| Skill | Evidence |
|---|---|
| **Test design** | Data-driven negative tests (76 cases in JSON), factories, page objects, self-cleaning fixtures, [custom assertions](#design-decisions) |
| **Finding real bugs** | [13 defects found in the API](#bugs-found-in-the-mock-api-and-fixed), each with a guarding test and a severity |
| **Mobile automation** | [A native Android app](#mobile-the-android-app-with-appium) tested with Appium: screen objects, every result checked against what the API stored, rotation, background and Back, failure screenshots, on an emulator in CI |
| **More than one protocol** | [A gRPC service](#grpc-the-same-users-over-a-second-protocol) tested for status codes, auth on every RPC, server streaming, agreement with REST, and a `.proto` contract check |
| **Beyond the response** | [Database tests](#the-database-postgres-in-docker) that read the tables: money stored exactly, no orphans, a unique-email race |
| **Performance engineering** | [Load tests with TP99 SLOs](#performance-testing), lost-write checks, and [LLM streaming metrics](#inference-performance) (TTFT, time between tokens) |
| **Resilience** | [Chaos tests](#chaos-testing-losing-an-inference-pod-under-load) and [zero-downtime upgrade tests](#rolling-upgrades-releasing-under-load) on Kubernetes |
| **CI/CD and infrastructure** | A [Helm chart](#run-on-kubernetes) with its tests as `helm test` pods and a values schema; [GitHub Actions](#cicd-github-actions) with Docker, a throwaway [AWS environment](#aws-qa-environment) created and deleted per run, OIDC instead of stored keys |
| **Quality metrics** | A [KPI dashboard](#qa-kpis) measured from the runs, not typed in |
| **Security habits** | Credentials masked in every log and report, and CI refuses to publish a report that contains one |

**Contents:** [Quick start](#quick-start) · [Docker](#or-in-docker-nothing-to-install-but-docker) ·
[Kubernetes](#run-on-kubernetes) · [Project layout](#project-layout) · [System under test](#the-system-under-test) ·
[Design decisions](#design-decisions) · [Mobile](#mobile-the-android-app-with-appium) · [gRPC](#grpc-the-same-users-over-a-second-protocol) · [Database](#the-database-postgres-in-docker) · [AWS](#aws-qa-environment) ·
[Reporting](#reporting) · [KPIs](#qa-kpis) · [Performance](#performance-testing) · [CI/CD](#cicd-github-actions) ·
[Bugs found](#bugs-found-in-the-mock-api-and-fixed)

> Why **Python + pytest + Playwright**: Playwright for Python is the same engine as Playwright for JS (same browsers,
> same auto-waiting, same locator API), and pytest fixtures keep test data and cleanup simple.

---

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

pytest                      # run everything (starts the mock server automatically)
```

| Command | What it runs |
|---|---|
| `pytest` | all tests |
| `pytest -m api` | API tests only |
| `pytest -m ui` | UI tests only |
| `pytest -m ui --headed` | UI tests in a visible browser |
| `pytest -m ui --browser firefox` | UI tests in another browser (chromium / firefox / webkit) |
| `pytest -m perf` | performance and concurrency tests (**not** included in a plain `pytest` run) |
| `scripts/mobile_test.sh` | the Android app tests: builds the app, starts an emulator and Appium, runs `pytest -m mobile` (**not** in a plain `pytest` run; setup in [Mobile](#mobile-the-android-app-with-appium)) |
| `pytest -k transaction` | tests with "transaction" in the name |
| `pytest -n auto` | all tests in parallel, one worker per CPU core (pytest-xdist; see below) |
| `ENV_NAME=staging pytest` | run against another environment (see below) |

After a run, open the report: `open reports/report.html`

### Or in Docker (nothing to install but Docker)

```bash
docker compose run --rm --build tests                  # API + UI + database tests in parallel: Postgres, the API and the tests in 3 containers
docker compose run --rm --build tests pytest -m perf   # performance tests (PERF_LOAD=3 docker compose run ... for 3x)
docker compose run --rm --build tests pytest -m api    # any pytest command works the same way
docker compose up --build api                          # just the API (and its database), at http://localhost:5050
docker compose exec db psql -U qa mock_payments        # look inside the database while it runs: \dt, SELECT * FROM users;
docker compose down                                    # stop and remove the containers and the database's data (the API keeps running until then)
```

Reports are written to `reports/` on your machine, as in a local run. CI runs these same commands.
See [The database](#the-database-postgres-in-docker) for how the three containers fit together.

Why `--build`: the code is copied into the images when they are built, and Compose reuses an existing image, so
without it a run after a code change tests the **old** code. With it, Docker rebuilds only what changed (cached
layers), so the browsers and `pip install` rerun only when `requirements.txt` changes. `--rm` removes the tests
container when it finishes; the API container keeps running until `docker compose down`.

### Run against a QA server

The tests image is built once and runs against any environment; only environment variables change.

**The API in Docker as the QA server.** On the QA machine, `docker compose up -d --build api` keeps the API running at
`http://<qa-machine>:5050`. Point tests at it from anywhere:

```bash
START_MOCK_SERVER=false API_BASE_URL=http://<qa-machine>:5050 BASE_URL=http://<qa-machine>:5050 pytest
```

**The tests container against a deployed QA server:**

```bash
docker compose run --rm --build --no-deps \
  -e API_BASE_URL=https://api.qa.mock-payments.example \
  -e BASE_URL=https://qa.mock-payments.example \
  -e API_KEY -e ADMIN_API_KEY \
  tests
```

- `--no-deps`: don't start the local API container; the tests only call the QA server.
- The gRPC tests look for the API's gRPC port at `GRPC_TARGET`: add `-e GRPC_TARGET=grpc.qa.mock-payments.example:443`, or
  `-e GRPC_TARGET=` to skip them if that environment doesn't expose gRPC.
- `-e API_KEY` with no value passes the key in from your shell or a CI secret. Keys are never in the image:
  `.dockerignore` keeps `.env` files out.
- The tests clean up the data they create, but on a shared QA server use dedicated test accounts, and run
  `pytest -m perf` only when the team agrees: 3× load on a shared server affects everyone testing on it.

**Where the API keys are stored:** never in the repository or the image.

| Where the tests run | Where the keys come from |
|---|---|
| Your laptop | Your shell (`export API_KEY=...`). Without Docker, also a git-ignored `.env.qa`, loaded with `ENV_NAME=qa pytest` |
| CI against a QA server | GitHub Actions secrets, masked in the logs |
| [AWS QA environment](#aws-qa-environment) | Generated fresh for every run, masked in the logs, and gone when the environment is deleted |

### Run on Kubernetes

The same two images, deployed with a **Helm chart** ([`charts/mock-payments`](charts/mock-payments)) to a local Kubernetes cluster
([kind](https://kind.sigs.k8s.io/): Kubernetes in Docker). The tests are part of the chart, as `helm test` pods. CI
runs this on every pull request and merge (job "Tests on Kubernetes"), including the
[chaos tests](#chaos-testing-losing-an-inference-pod-under-load) and the
[rolling-upgrade tests](#rolling-upgrades-releasing-under-load).

```bash
brew install kind kubectl helm     # once; also needs Docker running
scripts/k8s_test.sh                # cluster, images, Secret, chart, tests, chaos, upgrades: non-zero if any test fails
kind delete cluster --name qa      # remove the cluster
```

What the script does, by hand:

```bash
helm lint --strict charts/mock-payments                            # templates and values (values.schema.json)
helm upgrade --install mock-payments charts/mock-payments -n qa --wait --force-conflicts   # deploy, or update what changed
helm test mock-payments -n qa --filter name=tests                 # API + UI + gRPC tests, as a pod
helm test mock-payments -n qa --filter name=chaos                 # stop an inference pod under load
helm test mock-payments -n qa --filter name=upgrade               # release new versions under load
kubectl -n qa logs tests                                          # a test pod's output (kept until the next run)
```

| File in `charts/mock-payments` | What it defines |
|---|---|
| `values.yaml` | What changes per cluster: the images and pull policy (kind loads them; a cloud pulls from a registry), replicas, resources, which tests exist. `values.schema.json` rejects a typo or a wrong type before anything is deployed |
| `templates/api.yaml` | **Deployment** `api`: readiness and liveness probes, CPU/memory requests and limits, runs as non-root with a read-only filesystem. **Service** `api` with two named ports: `http://api:5050` and gRPC at `api:50052`, as in Docker Compose |
| `templates/inference.yaml` | **Deployment** `inference`: the same image as **two replicas**, with graceful shutdown (`preStop` pause, then `SIGTERM`) and `FAULT_INJECTION=on` for the chaos tests. **Service** `inference` |
| `templates/tests/functional.yaml` | **Pod** `tests` (`helm test`): `pytest -n auto` runs once (`restartPolicy: Never`: a failed run is a result, not something to retry); `/dev/shm` enlarged for Chromium |
| `templates/tests/chaos.yaml` | **Pod** `chaos`: runs `tests/chaos`, with a **ServiceAccount**, **Role** and **RoleBinding** that allow listing and deleting pods, and only in this namespace |
| `templates/tests/upgrade.yaml` | **Pod** `upgrade`: runs `tests/upgrade`, with its own **ServiceAccount**, **Role** and **RoleBinding** that allow changing the `inference` Deployment, and no others |
| `templates/_helpers.tpl` | Shared pieces: the standard labels, the security settings, and the test-pod template the three tests use |

`scripts/k8s_test.sh` creates the cluster, builds and loads the images, stores new API keys in the **Secret**
`api-keys`, installs the chart, runs the three `helm test` pods one after the other, and streams their output. On a
cloud cluster it sets the registry images with `--set` instead of editing YAML.

**Why these choices:**
- **The API keys aren't chart values.** Helm keeps a release's values in the cluster, where `helm get values`
  shows them. The script creates the Secret, and the chart only names it.
- **The tests are `helm test` hooks.** They run only when asked, not on every install, and stay after the run for
  their logs. They're Pods rather than Jobs because `helm test --logs` collects logs from Pods.
- **Object names are fixed** (`api`, `inference`), not prefixed with the release name. The tests reach the Services
  by those names, so it's one release per namespace.
- **`--force-conflicts`:** the upgrade tests change the `inference` Deployment themselves. On the next run, the chart
  takes those fields back instead of failing on a server-side apply conflict.
- **`restartToken`:** on kind the image tag is always `qa-api:local`, so the script sets a new token each run to
  restart the pods with the rebuilt image.

One API replica: the mock keeps its data in memory, so a second pod would hold different users. A real service
would scale out behind a shared database. The schema enforces it (`api.replicas` must be 1).

Looking around while it runs:

```bash
helm --kube-context kind-qa -n qa list                     # the release, its revision and status
kubectl --context kind-qa -n qa get pods                   # the API, inference and test pods
kubectl --context kind-qa -n qa logs -f tests              # the test output, live
kubectl --context kind-qa -n qa describe deployment api    # probes, limits, events
kubectl --context kind-qa -n qa port-forward svc/api 5050  # the API at http://localhost:5050
```

### Chaos testing: losing an inference pod under load

`tests/chaos` runs inside the cluster. Eight users stream chat replies from the two `inference` replicas without a
pause; partway through, one replica goes away. The test measures what the users saw:

| Failure | How | Must hold |
|---|---|---|
| **Graceful**: a rolling update or node drain | the pod is deleted: Kubernetes stops routing to it, `preStop` lets its open streams finish, then `SIGTERM` | **not a single failed reply** |
| **Crash**: the process dies | `POST /debug/crash` ends the server at once (that route only exists with `FAULT_INJECTION=on`, admin only); Kubernetes restarts the container | **no failure once both replicas are ready again**, never 2 s without a successful reply, availability ≥ 85% |

Both must be back to two ready replicas within 60 s. Typical results (kind on a laptop, six runs):

| Failure | Replies | Failed | Availability | Longest gap with no successful reply | Back to 2 replicas |
|---|---:|---:|---:|---:|---:|
| Graceful | ~490 | **0** | 100% | 0.2 s | 1.3–1.6 s |
| Crash | ~540 | 29–46 | 91.6–94.6% | 0.2–0.3 s | 1.8 s |

What it shows:
- **Graceful shutdown works only because of `preStop`.** Kubernetes removes a deleted pod from the Service and
  signals the container at the same moment. Run once without the pause, the graceful stop failed 5 of 485 replies
  (streams cut mid-reply); with it, 0.
- **A crash cuts the streams in progress, but the service stays up.** The failures are the replies being streamed
  at that moment, plus new requests that reach the dead pod in the second before its readiness probe fails. The
  other replica keeps answering throughout. A client that retries a cut stream would hide most of them; the test
  measures without retries, as a user without one would experience it.
- Inference requests authenticate with the API key itself (OpenAI-style), so the replicas share no login
  sessions: any pod can answer any request.
- As the container's first process, Python ignores `SIGTERM` by default; the server handles it, so a stopped pod
  exits at once instead of waiting out its grace period.

The test talks to the Kubernetes API with plain HTTPS and the pod's service-account token, so the tests image
needs no Kubernetes client.

### Rolling upgrades: releasing under load

`tests/upgrade` releases new versions of the `inference` service while eight users stream chat replies without a
pause. Every reply carries the version that answered it (the `X-App-Version` header), so the test can see the traffic
move. The Deployment starts one new pod at a time and stops an old one only when the new one is ready
(`maxSurge: 1`, `maxUnavailable: 0`).

| Release | What happens | Must hold |
|---|---|---|
| **A good version** | 1.0.0 to 2.0.0, one pod at a time | **not a single failed reply**, both versions answer during the overlap, only the new one afterwards |
| **A broken version** | the new pods crash at start, so they never become ready; the Deployment reports `ProgressDeadlineExceeded` after 30 s and the test rolls back, as `kubectl rollout undo` does | **not a single failed reply**, none from the broken version, two replicas available throughout |

Typical results (kind on a laptop, three runs):

| Release | Replies | Failed | Longest gap with no successful reply | Took |
|---|---:|---:|---:|---:|
| Good version | 512–559 | **0** | 0.2 s | 2.0–2.9 s |
| Broken version | 1,760–1,784 | **0** | 0.2 s | 30.6–31.3 s, detected at 30.3–31.1 s |

The tests were also checked against settings that should fail them:

| Change | Result |
|---|---|
| `preStop` removed | good version fails: 28 of 282 replies failed |
| `maxSurge: 0`, `maxUnavailable: 1` | broken version fails: only 1 of 2 replicas available during the failed release |

What it shows:
- **A rollout being "done" doesn't mean the old pods have gone.** `kubectl rollout status` reports success while the
  old pods are still in their 5 s `preStop` pause, and they can finish replies during it. The first version of these
  tests caught this: a test that started right after the previous rollout received 3 of 1,737 replies from the
  previous version. The tests now wait until those pods have exited.
- **Readiness keeps a broken release away from users.** A new pod gets traffic only once it's ready, so a version that
  can't start costs a stalled rollout, not an outage. The risk is a version that passes its probe and then fails on
  real requests, which only a canary or an automated post-release check would catch.
- **Nobody is told unless someone looks.** Kubernetes stalls a bad rollout but doesn't roll it back by itself. The
  release pipeline has to watch for `ProgressDeadlineExceeded` and act on it.
- **The overlap is the real compatibility test.** For a few seconds two versions answer at once. These replicas share
  no state, so that's safe here. With a shared database, the new schema would have to work with the old code too.

The rollout here changes an environment variable, because the local cluster has one image; on a real release it's the
image tag. Kubernetes treats both the same way: a new pod template starts a rollout.

### Test clusters on AWS, Google Cloud and Azure: create, test, destroy

`scripts/cluster.sh` runs the same Kubernetes tests (API + UI, chaos, rolling upgrades) on a throwaway cluster on any
of four platforms, and deletes it afterwards:

```bash
scripts/cluster.sh kind all      # local, free: create, test, destroy
scripts/cluster.sh eks  all      # AWS EKS        ~$0.27/hour while it exists, ~15 min to create
scripts/cluster.sh gke  all      # Google GKE     ~$0.14/hour,                  ~6 min
scripts/cluster.sh aks  all      # Azure AKS      ~$0.20/hour,                  ~6 min

scripts/cluster.sh eks plan      # or one step at a time: plan, create, test (as often as you like), destroy
scripts/cluster.sh eks create
scripts/cluster.sh eks test
scripts/cluster.sh eks destroy
```

`all` destroys the cluster even when a test fails or you press Ctrl-C, and still exits non-zero if the tests failed,
so it can run in CI as it is.

| Platform | What `create` makes (`infra/clusters/<cloud>/main.tf`) | Logged in with |
|---|---|---|
| kind | a local cluster in Docker; the images are loaded into it, not pushed | - |
| EKS | VPC with public subnets (no NAT gateway), EKS with 2 × t3.large, ECR repositories | `aws login` / `aws sso login` |
| GKE | zonal cluster (free control plane), 2 × e2-standard-2 on their own service account, Artifact Registry repository | `gcloud auth login` + `gcloud auth application-default login` |
| AKS | resource group with AKS (free tier) 2 × Standard_D2s_v5, a container registry only the nodes can pull from | `az login` |

On a cloud, `test` builds the two images for `linux/amd64` (the nodes' CPU, even on an Apple-silicon laptop), pushes
them with a new tag for each run, and runs `scripts/k8s_test.sh` with `KUBE_CONTEXT` and `IMAGE_REGISTRY` set, so the
chart is installed with those images (`--set images.api=...`, `images.pullPolicy=IfNotPresent`) instead of the local
ones. The rest of the script is the same as on kind.

**Safety.** Each cluster's Kubernetes API accepts only your current public IP (`TF_VAR_admin_cidrs` to change it). The
kubeconfig goes to `.clusters/<cloud>.kubeconfig` and never into `~/.kube/config`, and every resource is tagged
`purpose=test-cluster`. The Terraform state stays in `infra/clusters/<cloud>/` (git-ignored), so run `destroy` from
the same checkout. A shared team setup would keep it in a remote backend (S3, GCS, Azure Storage) instead.

---

## Project layout

```
.github/workflows/
  tests.yml           CI: functional + performance tests (in Docker), mobile tests (Android emulator), then QA KPIs,
                      on every pull request and merge to main
Dockerfile            Two images: api (the mock API) and tests (pytest + Playwright with browsers)
docker-compose.yml    Runs Postgres, the API and the tests in separate containers
mock_server/
  app.py              The system under test: a Flask stand-in for the API gateway + services
  grpc_server.py      The same users and transactions over gRPC, in the same process and store
  store.py            Where the API keeps users and transactions: Postgres (DATABASE_URL) or in memory
  schema.sql          The Postgres tables, created by the API when it starts
  static/index.html   Mock frontend (sign in, register user, send transaction, history)
mobile/
  android/            The Android app (Kotlin): sign in, send money, history; calls the same API
  appium-log-filters.json   Masks typed text (API keys) in Appium's log
grpc_api/
  users.proto         The gRPC contract (mockpayments.v1.UserService)
  users_pb2*.py       Generated from users.proto, never edited by hand
config.py             Environment configuration (which URLs, which API keys)
conftest.py           Starts the mock server once (also for parallel runs); fixtures: API clients, fresh_user
utils/
  factories.py        Test data factories (make_user, make_transaction) built on Faker
  test_data.py        Loads negative test cases from data/negative/*.json
  load.py             Load generator: parallel requests, latency percentiles, HTML/JSON report
  kube.py             The few Kubernetes API calls the chaos and upgrade tests make, over plain HTTPS
  assertions.py       Custom assertions with readable failure messages
  kpi.py              QA metrics review: output / input / operational metrics with goals and trends
  redact.py           Masks API keys and tokens before anything is logged or attached to a report
tests/
  api/                API tests: auth, users, transactions
    test_negative_data.py   Data-driven negative tests, one run per case in data/negative/
  grpc/
    test_user_service.py  gRPC: status codes, auth on every RPC, streaming, the same data as REST
    test_contract.py      The .proto contract: generated code up to date, field numbers never change
  ui/
    pages.py          Page Object for the frontend (MockPaymentsPage)
    test_ui_*.py      UI tests: registration, transactions, error messages
  mobile/
    screens.py        Screen objects for the Android app (LoginScreen, HomeScreen, HistoryScreen)
    conftest.py       The Appium session, the app started fresh per test, a new customer with their own API key
    test_mobile_*.py  Android app tests: sign in and out, payments, validation, history, rotation, background
  db/
    test_database.py  What the API actually stored: exact amounts, cascading deletes, the unique email under a race
  perf/
    test_performance.py   Load scenarios with TP99 SLOs + concurrency correctness checks
  chaos/
    test_pod_failure.py   Losing an inference pod under load, gracefully and by crash (inside Kubernetes)
  upgrade/
    test_rolling_upgrade.py   Releasing a good and a broken version under load (inside Kubernetes)
data/
  negative/           Negative test data: 76 invalid requests across 5 files (users, user updates,
                      transactions, API keys, auth headers), each with the expected error
  bugs.json           Bugs found before release, with severity (feeds the KPI report)
  *.json              Seed data for the scripts
scripts/              Load seed data into a running server by hand; k8s_test.sh (tests on a cluster);
                      cluster.sh (create / test / destroy a cluster on kind, EKS, GKE or AKS);
                      mobile_test.sh (build the Android app, start an emulator and Appium, run the mobile tests)
charts/
  mock-payments/             Helm chart: the API, the inference service, and the tests as `helm test` pods
allure/
  plugin/             Allure plugin: this project's logo and styles, and a clear empty state for Categories
infra/
  aws-setup.yml       One-time AWS setup: budget alert, GitHub OIDC login, least-privilege role for CI
  qa-env.yml          The per-run QA environment: one instance running the api image, open to the CI runner only
  clusters/           Throwaway test clusters (Terraform) for scripts/cluster.sh: eks/, gke/, aks/
docs/
  KPIs.md             QA KPI framework: every metric's definition, source, goal, and what happens when it's red
reports/              Generated: HTML report, JUnit XML, API log, failure screenshots (git-ignored)
```

---

## The system under test

The real system (Node/Express services behind an API gateway) isn't provided, so `mock_server/app.py`
implements the same contract in Flask. Users and transactions are stored in Postgres when it runs in Docker Compose,
and in in-memory dicts everywhere else; sessions are always in memory (Redis in the real system).

| Endpoint | Purpose | Responses |
|---|---|---|
| `POST /api/auth/token` | exchange an API key for a bearer token; the reply also says who the caller is (`role`, `userId`) | 200, 401 |
| `POST /api/users` | create user | 201, 400, 401, 409 |
| `GET /api/users/:id` | get user | 200, 401, 404 |
| `GET /api/users` | list users (**admin only**) | 200, 401, 403 |
| `PATCH /api/users/:id` | update user (own account only; admins any) | 200, 400, 401, 403, 404, 409 |
| `DELETE /api/users/:id` | delete user (**admin only**) | 204, 401, 403, 404 |
| `POST /api/users/:id/api-keys` | issue an API key for that user (**admin only**; used by the load tests to log in as many users) | 201, 401, 403, 404 |
| `POST /api/transactions` | create transaction (own account only) | 201, 400, 401, 403, 404 |
| `GET /api/transactions/:userId` | a user's transactions (own only; admins any) | 200, 401, 403, 404 |
| `POST /v1/chat/completions` | OpenAI-compatible chat, streamed (`"stream": true`) or not: the mock inference service (see [Inference performance](#inference-performance)) | 200, 400, 401 |
| `GET /ui` | mock frontend | 200 |

All errors use one shape, which the tests rely on:

```json
{"error": {"code": "VALIDATION_ERROR", "message": "Request validation failed",
           "details": {"email": "email must be a valid email address"}}}
```

Users `123` and `456` are always seeded. The same users and transactions are also served over gRPC on port 50052:
see [gRPC](#grpc-the-same-users-over-a-second-protocol).
`GET /api/transactions/:userId` returns an envelope: `{"count": 2, "transactions": [...]}`.

### Assumptions

The requirements call for authentication and authorization tests but don't define an auth scheme (no login endpoint,
keys or roles), so the mock API makes the smallest reasonable assumptions:

- Callers exchange an API key for a bearer token at `POST /api/auth/token`. No token or a bad token → **401**.
- Each key has a **role**: `user` (a customer) or `admin` (back-office staff). Two keys exist:
  - `user-api-key` → role `user`, acting as seed user `123` (John Doe).
  - `admin-api-key` → role `admin`, may act for anyone.
- Customers may only read and create **their own** transactions and update **their own** account; only admins may list or delete users. Otherwise → **403**.
- `accountType` (standard/premium) is the customer's product tier and **does not affect permissions**.
  John Doe is a premium customer with role `user`; permissions come only from the role on the API key.

The requirements also give no validation rules, so these were chosen as reasonable for a bank:

- **name:** 2–100 characters after trimming; no line breaks or control characters.
- **email:** one `@`, no spaces, a domain ending in a dot plus 2+ letters; local part ≤ 64 and total ≤ 254 characters (RFC 5321).
- **amount:** a finite JSON number (not a string or boolean), greater than 0, at most 1,000,000.00 per transaction, at most 2 decimal places.
- **Request bodies** must be JSON objects; a list or a bare string is a 400, never a crash.

---

## How the requirements are covered

| Requirement | Where |
|---|---|
| **API: CRUD** | `tests/api/test_users.py` (create, read, update), `tests/api/test_transactions.py` (create, list), `test_only_admin_can_delete_user` (delete) |
| **API: error scenarios** | 404 unknown user/sender/recipient, 409 duplicate email, 400 missing fields, 401 no token, 403 wrong role or not owner |
| **API: data validation** | `assert_valid_user` / `assert_valid_transaction`, response == request checks, and **76 data-driven negative cases** in `data/negative/` (wrong types, wrong body shapes, boundaries, several errors at once) |
| **API: authentication** | `tests/api/test_auth.py`: valid / invalid / missing key, missing token (401 `UNAUTHENTICATED`), bogus token (401 `INVALID_TOKEN`) |
| **API: authorization** | `tests/api/test_auth.py`: role checks (user can't list or delete users) and ownership checks (user can't read or create another user's transactions or update another user; admin can) |
| **UI: user registration** | `tests/ui/test_ui_users.py::test_register_user` |
| **UI: transaction creation** | `tests/ui/test_ui_transactions.py::test_transfer` |
| **UI: error messages** | `test_register_user_with_invalid_email`, `test_transfer_with_negative_amount_shows_error` |
| **Test data factories** | `utils/factories.py` (valid data), `data/negative/*.json` + `utils/test_data.py` (invalid data) |
| **Helper functions** | `Client` + fixtures in `conftest.py`, `MockPaymentsPage` in `tests/ui/pages.py` |
| **Environment configuration** | `config.py` + `.env.<name>` files |
| **Custom assertions** | `utils/assertions.py` |
| **Reporting: results (multiple formats)** | `reports/report.html` (people) + `reports/junit.xml` (CI) |
| **Reporting: screenshots on UI failure** | `reports/artifacts/<test>/test-failed-1.png` |
| **Reporting: API response logging** | `reports/api.log` + shown in the HTML report under each failed test |
| **Performance testing** | `tests/perf/test_performance.py`, report in `reports/performance.html` |

---

## Design decisions

**Each test creates its own data.** Fixtures like `fresh_user` create what a test needs through the API,
and factories generate unique values (Faker `unique.email()`). Tests don't depend on each other or on run order,
so any single test can be run alone. Fixed IDs are used only for the two seeded users.

**Tests clean up after themselves.** `fresh_user` uses `yield`: setup creates the user, the test runs, then teardown
deletes it with `admin_api` — even when the test fails. Nothing is left behind on a shared staging environment.
Teardown ignores a 404, so a test that deletes the user itself doesn't make cleanup fail.

**Factories with overrides.** `make_user()` gives a valid user; `make_user(email="bad")` gives an invalid one.
One factory produces both happy-path and negative-test data, and each test states only the field it cares about.

**Negative cases are data, not code.** Each invalid request lives in `data/negative/*.json` with a short name,
an optional `why`, and the expected status, error code and blamed fields. One test per file runs every case:
adding a case is one JSON entry, and the report names each one (`test_create_user_rejects[email-double-at]`).
Cases describe a change to valid factory data (`override` / `remove`), or a whole body when the shape itself is
the problem (`body`, `raw_body`). The assertion checks that **exactly** the expected fields are blamed: a server
that rejects for the wrong reason, or only reports the first problem, fails the test.

**Three API clients as fixtures.** `client` (logged out → 401 tests), `user_api` (user role, bound to user `123`),
`admin_api` (admin role). A test asks for the identity it needs by name; login and the `Authorization` header are handled
once in `Client.login`. Having both a user and an admin client is what makes the ownership tests possible: the same
request is sent twice and must be 403 for one caller and 200 for the other.

**Custom assertions that explain failures.** `assert_api_error(res, "EMAIL_EXISTS", 409)` checks status, error code
and message, and on failure prints the full response body, so a failure can be diagnosed from the report alone.

**Page Object Model for UI.** `MockPaymentsPage` holds every locator and user action (`open_and_sign_in`, `register`,
`send_transaction`). Tests read as user steps; a UI change means editing one file.

**`data-testid` locators.** Tests find elements by `data-testid`, not CSS classes or layout, so styling changes don't break them.

**Playwright `expect` for every UI check.** It retries until the condition holds (default 5 s), which avoids
the most common cause of flaky UI tests: reading the page before the server has answered.

**UI action, API verification.** `test_register_user` registers through the browser, then fetches the user through
the API to confirm what was actually stored. This checks that the UI and backend agree, not just what the screen shows.

**Parallel runs with pytest-xdist.** `pytest -n auto` starts one worker process per CPU core and hands each one a
share of the tests. Three things make that safe:
- *One server for all workers.* A session fixture would run once in every worker: four servers fighting over port
  5050. `conftest.py` starts the mock server in `pytest_configure` in the main pytest process instead, before any
  worker starts, and stops it in `pytest_unconfigure`. Workers are recognised by `config.workerinput`.
- *No shared data.* Every test creates its own users and transactions, so tests can run in any order and at the same
  time. Tests that read seed user 123's history only check what is inside one response.
- *One log file per worker.* Workers log to `reports/api-gw0.log`, `api-gw1.log`, ... instead of all writing over
  `reports/api.log`; the KPI coverage reads them all. JUnit and HTML reports are merged by xdist itself.

Load tests never run in parallel: workers would compete for the CPU and distort each other's latency. The perf
fixture skips them inside a worker, so `pytest -m perf` stays a single process. Measured on an 8-core laptop:
124 functional tests take 3.9 s in one process and 2.3 s with `-n auto`; CI and Docker use `-n auto`.

**Docker: one image for the API, one for the tests.** The tests image starts from Microsoft's Playwright image at
the same version as `requirements.txt`, so the browsers always match the library and nobody installs them by hand.
The API image holds only Flask and the mock server (about 50 MB). Keeping them apart mirrors production, where the
service and its test runner are deployed separately; pointing the tests image at staging is just a change of
`API_BASE_URL`. The API container has a health check, and the tests wait for it instead of sleeping.

---

## Mobile: the Android app with Appium

[`mobile/android`](mobile/android) is a small native Android app (Kotlin, Android 8 to 15) for the same mock payments
API: sign in with an API key, see your account, send money (transfer, deposit, withdrawal), and read your history.
It is a client of the API, as a consumer app would be, so the app and the API are tested together.
[`tests/mobile`](tests/mobile) drives it with **Appium** (UiAutomator2 driver) from pytest, on an emulator locally and in CI.

**Setup on a Mac, once** (about 7 GB with the emulator; Java 17 or later):

```bash
brew install --cask android-commandlinetools
export ANDROID_HOME=/opt/homebrew/share/android-commandlinetools
sdkmanager "platform-tools" "emulator" "platforms;android-35" "system-images;android-35;google_apis;arm64-v8a"
avdmanager create avd -n mock_payments_api35 -k "system-images;android-35;google_apis;arm64-v8a" -d pixel_6
npm install -g appium@4.0.2 && appium driver install uiautomator2@10.4.2
pip install -r requirements.txt                   # includes Appium-Python-Client
```

**Run:**

```bash
scripts/mobile_test.sh                    # build the app, start the emulator and Appium if needed, run the tests
scripts/mobile_test.sh -k rotation        # extra arguments go to pytest
```

It reuses an emulator or device that is already connected, and an Appium server already running at `APPIUM_URL`.
The tests run one at a time (one device). 20 tests take about 2½ minutes on an M-series Mac.

| Test | What it checks |
|---|---|
| Sign in | your name, account type and ID are shown; a wrong or empty key shows an error; an admin key is refused (the app is for customers) |
| Sign out, Back, background | after signing out, Back leaves the app instead of returning to the account; Back from home leaves the app still signed in; the session survives 3 s in the background |
| Payments | a deposit and a transfer are shown **and stored** (read back through the API); the recipient field appears only for transfers |
| Validation | negative, zero, 3-decimal, over-the-limit and empty amounts, and a missing or unknown recipient: each message appears under its field and **nothing is stored** |
| History | three transactions newest first, with exact amounts; an empty history for a new customer |
| Rotation | a payment being typed survives rotating the phone (amount and chosen type), and so does the result message |

**How it's built:**
- **Screen objects** (`tests/mobile/screens.py`), like the web UI's page object: tests say `home.send("deposit", "25.50")`,
  not which views to tap. Every view the tests use has an Android resource id, so a locator is just its name
  (`amount` → `com.example.mockpayments:id/amount`). No XPath, which breaks on layout changes and is slow on Android.
- **Set up and check through the API, act on the device.** Each test gets a brand-new customer and API key from the
  API (`mobile_user`), signs in on the phone, and then reads back what the API stored. A screen that says
  "completed" for a payment that was never saved fails the test. A history test creates its three transactions through
  the API, which is quicker than tapping, because the test is about the history screen.
- **One Appium session per run, a fresh app per test.** Installing the app and starting UiAutomator2 takes several
  seconds, so that happens once. Before each test the app is stopped and started again, which also ends its in-memory
  session, so every test starts at sign-in and no test depends on another.
- **Waits, not sleeps.** Every lookup waits up to 15 s for the view. A view that is still missing after 2 s may be off
  screen (in landscape, for example), so the wait starts scrolling. Scrolling sooner made every API wait cost a
  2 s swipe, and the suite ran 6 minutes instead of 2½.
- **Mobile-only behaviour gets its own tests:** rotation (the screen is recreated), Back, and the app going to the
  background. These are where mobile apps lose state.
- **Failures are easy to diagnose:** a failing test attaches a screenshot and the view hierarchy to the Allure report and
  saves the screenshot to `reports/artifacts/mobile/`. Appium's own log is `reports/appium.log`.
- **Secrets stay masked here too:** typed text is masked in Appium's log (`mobile/appium-log-filters.json`), the key
  field is a password field (the view hierarchy shows `••••`), and each test's key stops working when its user is deleted.
- **Which API:** the emulator reaches the machine it runs on at `10.0.2.2`, where the tests start the mock server. For
  another environment, build with `./gradlew assembleDebug -PapiBaseUrl=https://api.qa.example`. Plain HTTP is allowed
  only for `10.0.2.2` and `localhost` (`network_security_config.xml`).

`POST /api/auth/token` now also returns the caller's `userId` (and `null` for an admin), so the app can load "my
account" after signing in. The change only adds a field, and `tests/api/test_auth.py` covers it.

## gRPC: the same users over a second protocol

The API also serves its users and transactions over gRPC: `mockpayments.v1.UserService`, defined in
[`grpc_api/users.proto`](grpc_api/users.proto). It runs in the same process as the REST API
([`mock_server/grpc_server.py`](mock_server/grpc_server.py)) and uses the same store, API keys and validation rules.
So a user created over REST can be read over gRPC and the other way round, in memory or on Postgres.

| RPC | Kind | Errors |
|---|---|---|
| `GetUser` | unary | `NOT_FOUND` |
| `CreateUser` | unary | `INVALID_ARGUMENT` (the message names the field), `ALREADY_EXISTS` (email, case-insensitive) |
| `ListTransactions` | **server streaming**: one message per transaction, oldest first | `PERMISSION_DENIED` (another user's), `NOT_FOUND` |
| every RPC | | `UNAUTHENTICATED` without a valid key in the metadata: `authorization: Bearer <api key>` |

Money travels as whole cents (`int64 amount_cents`: 19.99 is 1999), so no client gets a float that drifts.
The port is 50052, not the usual 50051, because local tools such as Multipass often hold 50051.

**What changes when testing gRPC instead of REST**

| | REST | gRPC |
|---|---|---|
| Contract | the JSON shapes the tests assert | the `.proto` file, compiled into client code |
| Errors | HTTP status + JSON error body | a status code (`NOT_FOUND`, `INVALID_ARGUMENT`...) + a message |
| Credentials | `Authorization` header | metadata, sent with each call |
| Lists | one response, `{"count", "transactions"}` | a stream of messages; an error arrives while the stream is read |
| Timeouts | per request | a deadline on every call (5 s in the tests), so a hung server fails a test instead of hanging the run |
| Compatibility | field names | **field numbers**: renumbering a field breaks every deployed client, even with the same name |

**The tests** (`tests/grpc`, 29 cases):

- **Every RPC's status codes**, including each invalid field and a duplicate email in different case.
- **Authentication on every RPC**, not only one: no key and a wrong key, for all three.
- **Streaming:** all transactions, in order, with exact cents (0.01, 19.99, 999,999.99), and an empty stream that
  ends cleanly. Permission is checked before the user lookup, so `NOT_FOUND` can't reveal which users exist.
- **Both protocols agree:** a user created over REST reads the same over gRPC, and the other way round,
  timestamps included.
- **The contract** (`test_contract.py`, no server needed): the generated code matches `users.proto`, and existing
  field numbers, enum values and RPC signatures haven't changed. Adding a field with a new number passes.

Each call is logged to `api.log` and attached to the Allure report like the REST calls, with the API key masked in
the metadata.

**Checked by breaking things on purpose:**
- Removing the permission check fails 2 tests.
- Computing cents as `int(amount * 100)` fails the streaming test, because 19.99 becomes 1998.
- Renumbering `User.email` fails the contract test: before regenerating the code, the generated-code check fails;
  after regenerating, the field-number check fails.

**Where they run:** a plain `pytest` (the mock server starts its gRPC side on the port in `GRPC_TARGET`), Docker
Compose (`api:50052`, on Postgres), and Kubernetes (the `api` Service has two named ports, `http` and `grpc`). The
AWS QA environment opens only the REST port, so CI runs the tests there with `GRPC_TARGET` empty, and they skip
themselves the way the database tests do without `DATABASE_URL`.

After changing `users.proto`, regenerate the code:

```bash
python -m grpc_tools.protoc -I . --python_out=. --pyi_out=. --grpc_python_out=. grpc_api/users.proto
```

---

## The database (Postgres in Docker)

In Docker Compose the API stores its users and transactions in a real Postgres database, running in its own
container. Three containers, each with one job:

```
  docker-compose.yml: one private network, each container reachable by its service name

  ┌────────────┐   HTTP    ┌────────────┐    SQL    ┌────────────┐
  │   tests    │ ────────► │    api     │ ────────► │     db     │
  │  pytest +  │           │   Flask    │           │  Postgres  │
  │ Playwright │ ───────────────────────────────────►            │
  └────────────┘   SQL: tests/db reads the tables   └────────────┘

  start order:  db (healthy: pg_isready)  →  api (healthy: answers on /)  →  tests
```

**Dockerfile vs. Compose.** A Dockerfile describes how to build *one* image. `db` needs no Dockerfile at all: it
runs the official `postgres` image as it is, configured by environment variables (`POSTGRES_USER`, `POSTGRES_DB`).
`api` and `tests` are built from this repo's Dockerfile. Compose then runs all three together: one network, the start
order (`depends_on` with `condition: service_healthy`), and each container's settings.

**How the containers find each other.** By service name: the API connects to `postgresql://...@db:5432/mock_payments`, the
tests call `http://api:5050`. Docker's network resolves `db` and `api` to the right container. Only the API's port is
published to your machine (`5050:5050`); the database is reachable from the other containers only, which is how a
production database should be too. To look inside it, `docker compose exec db psql -U qa mock_payments`.

**Where the data lives.** In memory (`tmpfs`), on purpose: each `docker compose down` throws the data away, so the
next run starts from an empty database, and memory is faster than disk. A real service would keep it on a named
volume (`volumes: [db-data:/var/lib/postgresql/data]`), which survives `down` and is deleted only by `down -v`.

**The same image, with or without a database.** The API reads `DATABASE_URL`: set, it uses Postgres; not set, the
in-memory store (`mock_server/store.py`, two classes with the same methods). So a plain `pytest`, the Kubernetes
cluster and the AWS QA environment keep working unchanged, and the database tests skip themselves there. Which
database the *tests* check is set like every other environment setting, in `config.py` (`DATABASE_URL`, or
`.env.<ENV_NAME>`).

**What the database tests check** (`tests/db`, marker `db`). An API test only sees the response, and a response
can look right while the stored data is wrong. These tests call the API, then read the tables:

| Test | The bug it would catch |
|---|---|
| a created user is in `users` with the same fields | a 201 that saved nothing, or saved something else |
| amounts like `0.1` and `999999.99` are stored exactly | money in a float column (`0.1` is not exact as a float) |
| deleting a user deletes their transactions | orphaned rows left behind |
| a rejected request (400) stores nothing | validation that runs after the insert |
| a user inserted straight into the table is served by the API | the API caching or reading from somewhere else; also shows test data set up in the database |
| 10 sign-ups with the same email at the same moment: one 201, nine 409 | a check-then-insert race: only the database's unique index on `lower(email)` prevents it |

The last test was checked by breaking it on purpose: without the unique index, all 10 sign-ups succeeded and the test
failed. With it, exactly one does.

---

## AWS QA environment

On every merge to main, a CI job creates a real QA environment on AWS, runs the API + UI tests against it, and
deletes it: the same test image as everywhere else, pointed at a different address.

| Stage | How |
|---|---|
| **Create** | `infra/qa-env.yml` (CloudFormation): one `t3.micro` that builds the `api` image from the run's exact commit, with the same Dockerfile as locally |
| **Test** | `docker compose run --no-deps -e API_BASE_URL=http://<instance>:5050 ... tests`, as in [Run against a QA server](#run-against-a-qa-server) |
| **Delete** | always, also when tests fail or the run is cancelled; then CI checks no instance tagged `project=qa-env` is left, and fails if one is |

**Cost controls**
- The environment exists only during a run (a few minutes); the run summary shows its lifetime and estimated cost.
- Safety net: the instance terminates itself after 60 minutes even if CI never deletes it (`shutdown` with
  `InstanceInitiatedShutdownBehavior: terminate`).
- A monthly **budget alert** is defined as code in `infra/aws-setup.yml` (emails at 85% and 100% of $5, and when the
  forecast passes it). The email address is a deploy-time parameter, so it isn't in the repository.

**Security controls**
- **No AWS keys in GitHub.** CI signs in with GitHub's OIDC token for short-lived credentials. The role
  (`infra/aws-setup.yml`) trusts only `main` of this repository, so pull requests and forks can't use it, and it
  matches GitHub's immutable subject (owner and repository IDs), so a recreated repository with the same name can't.
- **Least privilege.** The role can create and delete `qa-env-*` stacks, launch only `t2/t3.micro` in one region,
  and delete only resources tagged `project=qa-env`.
- **Not public.** Port 5050 is open to the CI runner's IP address only; the instance requires IMDSv2.
- **New API keys every run**, generated in CI, masked in the CI log and in every report, never stored.

One-time setup (an admin, in the AWS console): deploy `infra/aws-setup.yml` as a CloudFormation stack (set
`CreateGitHubOIDCProvider` to `false` if the account already has GitHub's identity provider), then save its outputs
as repository variables `AWS_ROLE_ARN` and `AWS_REGION`. Without them the job is skipped.

---

## Environment configuration

Settings come from environment variables, optionally loaded from `.env.<ENV_NAME>` (default `local`):

| Variable | Default | Meaning |
|---|---|---|
| `ENV_NAME` | `local` | which `.env.<name>` file to load |
| `BASE_URL` | `http://localhost:5050` | frontend URL |
| `API_BASE_URL` | `http://localhost:5050` | API gateway URL |
| `API_KEY` / `ADMIN_API_KEY` | demo keys | credentials for the user / admin role |
| `START_MOCK_SERVER` | `true` | `false` when testing a deployed environment (and in Docker, where the API has its own container) |
| `GRPC_TARGET` | `localhost:50052` | the API's gRPC port (`host:port`); empty skips the gRPC tests |

Example `.env.staging` (git-ignored, so real keys are never committed):

```
BASE_URL=https://staging.mock-payments.example
API_BASE_URL=https://api.staging.mock-payments.example
API_KEY=...
ADMIN_API_KEY=...
START_MOCK_SERVER=false
```

---

## Reporting

Every run writes to `reports/`:

| File | For |
|---|---|
| `report.html` | people: results, durations, error details and captured API logs per test |
| `junit.xml` | CI tools (Jenkins, GitHub Actions, GitLab) |
| `api.log` | every API request and response (method, URL, status, bodies), **credentials masked** (`api-gw*.log` per worker with `-n`) |
| `allure-results/` | raw results for the **Allure report**: each test with its API calls attached, grouped by layer and module |
| `artifacts/<test>/test-failed-1.png` | screenshot of the browser at the moment a UI test failed |
| `performance.html` / `performance.json` | after `pytest -m perf`: req/s, TP50/TP90/TP99/TP99.9, errors and pass/fail per scenario |
| `kpi.md` / `kpi.html` / `kpi.json` | after `python -m utils.kpi`: the QA metrics review, as the CI summary, a dashboard, and data (see below) |

**Allure report.** Every merge to main publishes it to GitHub Pages, so anyone can open it without downloading
anything: **https://ai-musician.github.io/qa-automation-framework/report/**. It shows each test's API calls (request and
response), groups tests by layer (API / UI / Performance) and module, sorts failures into product defects and test
defects, links back to the CI run, and keeps history, so the trend charts and each test's past results build up
run after run. Locally: `brew install allure`, then `allure serve reports/allure-results`.

**Credentials are masked everywhere** (`utils/redact.py`): `api.log`, the HTML report and the Allure report are CI
artifacts, the Allure report is public, and against staging the keys are real secrets. Two layers: known values
(the configured API keys and every token the tests receive, wherever they appear) and secret-looking fields
(`apiKey`, `api_key`, `token`, `password`...), including in Allure's record of test parameters. Masking works on the
text, so the log still shows exactly what was sent, broken JSON included. `tests/api/test_secrets_not_logged.py`
covers each shape a key arrives in, and CI refuses to publish the Allure report if a key is found in it anyway.
Masked test parameters are excluded from Allure's test identity (the pytest case id is used instead): otherwise
cases whose inputs mask to the same text would be merged as "retries". CI also refuses to publish a report that
shows a different number of tests than JUnit says ran.

---

## QA KPIs

Every CI run ends with a **QA metrics review** on its summary page (`utils/kpi.py`, standard library only), and
every merge to main publishes it as the site's landing page: **https://ai-musician.github.io/qa-automation-framework/**
(the run's status and suites, tests per merge to main from the report's history, the key signals, login TP99
against its recent median, coverage, a searchable table of every metric that opens to show where each number comes
from, TP99 against each API's SLO, the environment, and bugs by severity; light and dark mode with a switch, works on
a phone, and its data downloads as `kpi.json`).
The full definitions, goals and reasoning are in **[docs/KPIs.md](docs/KPIs.md)**; in short:

| Section | Metrics | Goals |
|---|---|---|
| **Output**: what customers feel | availability under load (+ error budget used); APIs within their TP99 SLO; login TP99 with its trend; lost or duplicated records under load | ≥ 99.9%; all; ≤ 250 ms; 0 |
| **Input**: what the team controls | documented status codes tested; functional tests passing; bugs caught before release by severity; open critical bugs | 100%; 100%; tracked; 0 |
| **Operational excellence**: health of main | change failure rate; time to restore main; time from push to result; merge frequency | ≤ 15%; ≤ 1 h; ≤ 10 min; tracked |
| **API latency** | TP50 / TP90 / TP99 / TP99.9 per scenario, with a TP99 sparkline over the last 8 merges to main | TP99 ≤ each API's SLO |

How it works:
- **Measured, not typed in.** Coverage compares the README's API table with `api.log` (every request the tests sent);
  latency comes from `performance.json`; the operational metrics and trends come from this workflow's history on
  main through the GitHub CLI. The one hand-kept input is bug severity in `data/bugs.json`.
- **Callouts first.** Every red metric, and every TP99 more than 40% (and 2 ms) worse than its median over the last
  8 merges beyond the whole run's drift (a slow CI machine slows every scenario together), is listed at the top, so a review starts with what needs attention.
- **It reports; it never fails the build.** The tests do that: a missed TP99 SLO, a single error under load or a lost
  record fails the performance job.

Status-code coverage earned its place on its first run: it listed 7 documented responses no test checked (401 on
five routes, two 404s). Tests for them were added, and it now reports 35 / 35.

Run it locally after the tests: `pytest`, then `python -m utils.kpi --perf <folder with performance.json>`
(`pytest -m perf` writes its own `junit.xml` and `api.log` to `reports/`, so keep its `performance.json` elsewhere or run it first).

---

## Performance testing

The framework includes a small, dependency-free load generator (`utils/load.py`: threads + `requests`) and seven scenarios, plus the
[inference sweep](#inference-performance) below:

| Scenario | Load | Checks |
|---|---|---|
| login | 200 requests, 10 parallel, one user | TP99 ≤ 250 ms, 0 errors |
| login, different users | 200 users, each with their own API key, 10 parallel | TP99 ≤ 250 ms, 0 errors, and **each token belongs to its user**: it reads its own user's transactions (200) and is refused the next user's (403) |
| get user | 500 requests, 20 parallel | TP99 ≤ 150 ms, 0 errors |
| create user | 300 requests, 20 parallel | TP99 ≤ 250 ms, 0 errors |
| create transaction | 300 requests, 20 parallel | TP99 ≤ 250 ms, 0 errors, **no lost writes**: the account history grows by exactly the number of 201s |
| history read + write mix | 400 requests, 20 parallel, half reads, half writes | TP99 ≤ 300 ms, 0 errors (reading a list while it's being written to is a classic crash) |
| same email ×20 in parallel | 20 sign-ups at once with one email | **exactly one** 201, nineteen 409s, and the email stored once |

Why different users: 200 logins by one user mostly measure a cache, and in a real system would run into per-user
rate limits or account lockout. The `login_users` fixture uses the admin key to create the users and their keys
(`POST /api/users/:id/api-keys`) before timing starts, and deletes them afterwards. Against staging, that admin
credential would be the only secret; the test users are created fresh on every run, so no keys are stored anywhere.

How it measures: each run starts with 10 unmeasured warm-up requests, then reports requests per second and
TP50/TP90/TP99/TP99.9/max latency. A scenario passes when **TP99** is within its SLO **and** no request failed. The
SLO is on the tail, not the average or the median: at 1,000 requests a minute, a slow p99 is still 10 slow requests
a minute for real customers. TP99.9 is reported but only means something with 1,000+ requests per scenario.

Example run on a laptop against the mock server: TP99 between 5 and 30 ms, 1,900–3,400 requests/second, no errors.

What the numbers mean and don't mean:
- The targets are generous because the mock is a single Flask dev server on the same machine as the tests.
  Against a real environment they'd come from the team's SLOs, and the same scenarios run with
  `ENV_NAME=staging pytest -m perf`.
- The concurrency checks matter more than the milliseconds for a fintech: lost transactions or duplicate accounts
  under load are correctness bugs, not speed problems.
- The duplicate-email check passed in 15 repeated runs, but the mock still checks "is this email taken?" and
  saves in two steps. A real service needs a unique index on email (MongoDB) so the database rejects the
  second insert; the test is there to catch it if that ever regresses.

### Inference performance

LLM inference services are judged by different numbers than a REST API, so the mock also serves an
OpenAI-compatible chat endpoint (`POST /v1/chat/completions`, streamed as server-sent events with
`"stream": true`), and `run_stream_load` in `utils/load.py` times every token as it arrives:

| Metric | What it tells you | SLO here |
|---|---|---|
| **TTFT** (time to first token) | how long a user stares at a blank screen | TP99 ≤ 250 ms, up to capacity |
| **Time between tokens** | whether text streams smoothly once it starts | TP99 ≤ 50 ms, at any load |
| **Output tokens/s** | throughput: all streams together | measured |

`test_chat_streaming_under_load` sweeps **1, 8, 16 and 32 concurrent users**, and also checks that every user gets
their own, complete reply (each prompt carries a marker the reply must start with, so mixed-up streams fail),
that no stream is cut short, and that requests past capacity wait rather than fail.

The mock works like a model server with a fixed batch: it generates 16 replies at once, 20 ms to read the prompt
and 10 ms per token. A laptop run shows the knee capacity planning looks for:

| Users | TTFT TP50 | TTFT TP99 | Between tokens TP99 | Output tokens/s |
|---:|---:|---:|---:|---:|
| 1 | 30 ms | 32 ms | 13 ms | 81 |
| 8 | 37 ms | 44 ms | 18 ms | 631 |
| 16 | 32 ms | 51 ms | 18 ms | 1,238 |
| 32 | 417 ms | 821 ms | 19 ms | 1,267 (saturated) |

Up to 16 users, throughput grows almost linearly and TTFT stays flat. At 32, throughput stops growing and TTFT
jumps 16×: half the requests queue for a free slot. Once a reply starts, it streams just as smoothly, which is why
TTFT and time between tokens are measured separately. Against a real inference service, the same test finds the
concurrency where TTFT leaves its SLO: the point to scale out, or to queue and shed load.

No model runs here: each token is a word, at a fixed pace. The value is in the method, which carries over to a real
endpoint by changing `API_BASE_URL` and the model name.

## CI/CD (GitHub Actions)

`.github/workflows/tests.yml` runs on every **pull request** to `main` (again on each new push to it) and on every
**merge** to `main`. It can also be started by hand from the Actions tab.

Both test jobs run in **Docker** (`docker compose run --rm tests ...`), the same commands as on a laptop, so a
failure in CI can be reproduced locally with one command. The API runs in its own container, and the tests reach it
by its service name (`http://api:5050`), as they would reach a deployed service.

| Job | Runs | Pull request | Merge to `main` |
|---|---|---|---|
| **API + UI tests** | `docker compose run --rm tests` | ✅ | ✅ |
| **Performance tests** | `docker compose run --rm tests pytest -m perf`, only if the first job passed; on a pull request, also only if a performance-relevant file changed (not docs, the README, or the dashboard and report styling) | normal load (`PERF_LOAD=1`): a quick check before merging | **3× load** (`PERF_LOAD=3`), on the code that gets deployed |
| **Mobile tests** | builds the Android app, starts an Android 15 emulator, runs `scripts/mobile_test.sh` | ✅ | ✅ |
| **QA KPIs** | `python -m utils.kpi` on the two jobs' reports, always | ✅ | ✅ |
| **Allure report** | builds the report from the API + UI, performance and mobile results, with history, and publishes it to GitHub Pages | - | ✅ |
| **Tests on AWS QA environment** | creates the environment, runs API + UI tests against it, deletes it, checks nothing is left | - | ✅ |

- **Allure report** runs on merges to main only (the report is public), also when tests failed, since a red run is
  the one worth looking at. It refuses to publish if a credential made it into the report.
- A third job, **QA KPIs**, always runs after the other two (also when they failed or performance was skipped)
  and adds the [QA metrics review](#qa-kpis) to the summary page. It reports; it never fails the build.
- Reports are attached to every run under **Artifacts** (HTML report, JUnit XML, API log, failure screenshots,
  performance HTML/JSON), even when tests fail.
- Performance results appear as a table on the run's **summary page**, so a reviewer sees TP99 and errors per scenario
  without downloading anything.
- A new push to a PR cancels the previous, now outdated run.
- Performance tests are skipped when a change can't affect performance: they run only if the server code
  (`mock_server/*.py`), `tests/perf/`, `utils/`, test setup (`conftest.py`, `config.py`, `pytest.ini`), `requirements.txt`
  or the workflow changed. A README or `.gitignore` edit runs the API + UI tests only. Manual runs always include them.
- The same Docker stages (tests, performance, KPI review) are also in a [`Jenkinsfile`](Jenkinsfile). It is a
  sketch: it doesn't run the Kubernetes, Allure or AWS jobs, and GitHub Actions stays the main CI.
- **CI is the pre-release regression gate.** A failing test fails the run. To make it block merging, set both test
  jobs as **required status checks** in the branch protection settings for `main` (not enabled in this repository
  yet).

Run the same load locally: `PERF_LOAD=3 pytest -m perf`.

## Bugs found in the mock API (and fixed)

Writing tests against earlier versions of the mock API surfaced these defects. The bottom five were all found
by the data-driven negative tests on their first run (16 of 76 cases failed against the old server). The same list, with a severity for each, is in
`data/bugs.json` and feeds the [QA KPIs](#qa-kpis):

| Bug | Impact | Fix |
|---|---|---|
| `amount: "abc"` → **500 Internal Server Error** (`"abc" <= 0` raises in Python) | bad input crashes the server instead of a 400 | check the type before the value |
| Transactions accepted for **users that don't exist** | money "sent" from or to nobody | 404 `USER_NOT_FOUND` / `RECIPIENT_NOT_FOUND` |
| Transfer with no `recipientId`, or to yourself, accepted | invalid financial records | 400 with a field-level message |
| `GET /api/transactions/:userId` returned **404 for a user with no transactions** | clients can't tell "no data" from "no user" | `200` with an empty list for an existing user, 404 only for unknown users |
| Any logged-in user could list all users | no authorization | admin-only, 403 for other roles |
| Any logged-in user could **read or create any user's transactions** | one customer's key exposes everyone's financial data | tokens carry an identity; ownership is checked before the resource lookup (403, and no 404 that leaks who exists) |
| Any customer could **update any other user** (e.g. change their account type); found while writing the update test | one customer can change another customer's account | `PATCH` checks ownership too; `test_user_cannot_update_other_user` guards it |
| Validation errors returned a generic message | the UI can't show which field is wrong | `details` keyed by field |
| A JSON **list or string body crashed** user creation, transactions and login (**500**); so did `apiKey` sent as a list | any malformed client request takes down the handler | bodies must be JSON objects → 400 (login → 401) |
| **Invalid emails accepted**: `@qa.test`, `ann@@qa.test`, `ann lee@qa.test`, `ann@qa.`, a 65-character local part | accounts created with addresses that can never receive mail | stricter email rule with RFC length limits |
| Names with **line breaks** and names over 100 characters accepted | broken CSV exports, statements and logs | 2–100 characters, no control characters |
| An amount of **`1e309` (Infinity) was accepted** and stored | an infinite balance; the API then returns invalid JSON | amounts must be finite |
| **No upper limit** on a transaction amount | one request can move any amount | at most 1,000,000.00 per transaction |

---

## What I'd add with more time

- **More negative data:** Unicode edge cases (emoji, right-to-left text, look-alike letters in emails),
  very large request bodies, and duplicate JSON keys.
- **Fail on performance regressions:** the KPI review already calls out a TP99 that is 40% worse than its trend over
  the last 8 merges; on a real service with stable test hardware I'd make that block the merge, not just warn.
- **Contract tests:** validate responses against an OpenAPI schema so services and the gateway can't drift apart.
- **More gRPC:** `buf breaking` against main instead of the hand-written field-number check, rich error details
  (`google.rpc.BadRequest` naming each invalid field), TLS, the standard health service for Kubernetes gRPC
  probes, and load tests over gRPC (ghz).
- **Bigger load tests:** k6 or Locust for longer runs (soak tests over hours, ramping to find the breaking point),
  run from CI against staging rather than a laptop.
- **Cross-browser UI runs:** chromium, firefox and webkit in CI.
- **iOS:** the same screens as a SwiftUI app with matching `accessibilityIdentifier`s, tested through Appium's
  XCUITest driver on a macOS runner. The screen objects already locate views by name only; iOS would map those
  names to accessibility ids instead of Android resource ids.
- **Real devices:** the mobile suite on a device farm (AWS Device Farm, BrowserStack or Sauce Labs) across Android
  versions and screen sizes, plus a release build with R8 enabled, since minification can break what debug builds hide.
- **System-level testing on VM images (planned, not built):** run the suite against full VM images on KVM, to cover
  the operating system, drivers and boot, not only the containers tested here.

---

## Try the API by hand

```bash
python -m mock_server.app                                   # terminal 1

# terminal 2: get a token, then use it
TOKEN=$(curl -s -X POST localhost:5050/api/auth/token -H "Content-Type: application/json" \
        -d '{"apiKey": "user-api-key"}' | python -c 'import sys,json; print(json.load(sys.stdin)["token"])')

curl -X POST localhost:5050/api/users -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     -d '{"name": "Ann Lee", "email": "ann@qa.test", "accountType": "premium"}'
curl localhost:5050/api/users/123 -H "Authorization: Bearer $TOKEN"
```

Or open http://localhost:5050/ui and sign in with `user-api-key`.

The gRPC side, while the server runs:

```bash
python - <<'EOF'
import grpc
from grpc_api import users_pb2, users_pb2_grpc

stub = users_pb2_grpc.UserServiceStub(grpc.insecure_channel("localhost:50052"))
print(stub.GetUser(users_pb2.GetUserRequest(id="123"), metadata=[("authorization", "Bearer user-api-key")], timeout=5))
EOF
```

To load the sample data in `data/`: `python scripts/create_users.py`
