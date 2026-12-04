# Daybook task tracker

Open `/app` to add a task, mark it complete or reopen it. Both web replicas use an internal task service backed by SQLite on a persistent Kubernetes volume. Read the shared list as JSON at `/api/tasks`. The cluster needs a default StorageClass that provisions ReadWriteOnce volumes.

A commit moves from an HTTP test to a container build, a Kubernetes rollout and a Prometheus query. The Python API returns its build revision so the pipeline can check which release served the request.

## Run the demo

Run these commands from the project root with Python 3, Docker, kind and kubectl installed. The example creates a disposable cluster named `mini` and uses its context for subsequent commands.

```sh
python3 -m unittest -v
kind create cluster --name mini
kubectl config use-context kind-mini
docker build --build-arg REVISION=daybook-1 -t devops-mini:daybook-1 .
kind load docker-image devops-mini:daybook-1 --name mini
kubectl apply -f namespace.yaml
bash scripts/deploy.sh devops-mini:daybook-1
python3 scripts/verify.py daybook-1
```

A successful check reports the expected revision, two scraped replicas, at least one successful GET and a healthy alert rule. To try a second release, build and load a fresh tag with a matching revision, then repeat the deploy and verify commands with that revision.

## Inspect the running service

In separate terminals, run these forwards against the demo cluster.

```sh
kubectl -n devops-mini port-forward svc/api 8080:8080
kubectl -n devops-mini port-forward svc/prometheus 9090:9090
```

Visit [Daybook](http://localhost:8080/app), add a task, then select **Complete** and **Reopen**. Run `curl http://localhost:8080/` to see the revision. Visit [Prometheus](http://localhost:9090/) and run one of these queries.

| Query | What it shows |
| --- | --- |
| `up{job="mini-api"}` | One sample per replica. Each healthy target has value 1. |
| `sum by (status) (demo_requests_total{job="mini-api"})` | Application requests grouped by HTTP status across the current replicas, excluding health checks and scrapes. |
| `sum by (status) (rate(demo_requests_total{job="mini-api"}[1m]))` | Requests per second over the last minute. |

Generate a few requests to `/` and `/missing` to see both status codes. Prometheus discovers pod IPs through the headless Service using the default Kubernetes DNS domain, `cluster.local`. It scrapes every five seconds. Prometheus data lives in an ephemeral volume and is retained for up to six hours while the Prometheus pod exists.

To demonstrate the availability alert on the disposable cluster, scale the API down and watch [Prometheus Alerts](http://localhost:9090/alerts). After discovery observes the outage, the rule stays pending for 30 seconds before firing. Restore both replicas and rerun the verification to confirm recovery.

```sh
kubectl --context kind-mini -n devops-mini scale deployment/api --replicas=0
# After observing the firing alert
kubectl --context kind-mini -n devops-mini scale deployment/api --replicas=2
python3 scripts/verify.py daybook-1
```

## GitHub Actions delivery

Place this directory's contents, including `.github`, at the root of a GitHub repository with Actions enabled.

1. Pull requests and pushes to `main` run the HTTP test, build the container, install it in a fresh kind cluster, deploy Prometheus and run the verification script.
2. After a successful push build on `main`, the publish job loads the tested image artifact and pushes it to `ghcr.io/<owner>/<repository>:<commit-sha>`. The job uses the repository token with package write permission.
3. To enable continuous deployment to an existing staging cluster, create the `devops-mini` namespace there with `kubectl apply -f namespace.yaml`. Set the **repository variable** `DEPLOY_STAGING=true` and add a **staging environment secret** named `KUBECONFIG_B64` containing a base64-encoded, self-contained kubeconfig. The runner needs network access to the API server. The credential needs namespace-scoped access to apply ConfigMaps, Services, PersistentVolumeClaims and Deployments, watch rollouts and read Services through the API proxy.
4. Give the cluster pull access to the GHCR package. For a private package, attach a registry pull secret to the namespace's default service account. The staging job deploys the published digest, waits for readiness and checks the deployed revision and monitoring. The hosted runner builds for Linux AMD64, so staging needs compatible nodes.

## Rollback and cleanup

To roll back the API after a second rollout, run `kubectl -n devops-mini rollout undo deployment/api`, wait with `kubectl -n devops-mini rollout status deployment/api`, then run `python3 scripts/verify.py PREVIOUS_REVISION`. Revert the corresponding source change before the next release if the rollback should persist.

Remove the disposable kind cluster with `kind delete cluster --name mini`. On a shared cluster, delete only the project namespace with `kubectl delete namespace devops-mini` when its resources, saved tasks and metrics are no longer needed.
