"""Check the deployed revision, both scrape targets, traffic and the alert rule."""
import json
import subprocess
import sys
import time
from urllib.parse import urlencode

BASE = "/api/v1/namespaces/devops-mini/services/"


def fetch(service, path):
    raw = subprocess.check_output(
        ["kubectl", "--request-timeout=5s", "get", "--raw", BASE + service + "/proxy/" + path]
    )
    return json.loads(raw)


def scalar(query):
    data = fetch("prometheus:9090", "api/v1/query?" + urlencode({"query": query}))
    rows = data["data"]["result"]
    return float(rows[0]["value"][1]) if rows else 0


def verify(revision):
    response = fetch("api:8080", "")
    if response != {"service": "devops-mini", "revision": revision}:
        raise RuntimeError(f"Unexpected release: {response}")
    tasks = fetch("api:8080", "api/tasks")
    if not isinstance(tasks, list):
        raise RuntimeError("Task store did not return a task list")
    replicas = scalar('sum(up{job="mini-api"})')
    requests = scalar('sum(demo_requests_total{job="mini-api",status="200"})')
    groups = fetch("prometheus:9090", "api/v1/rules")["data"]["groups"]
    healthy = any(rule["name"] == "MiniApiUnavailable" and rule["health"] == "ok"
                  for group in groups for rule in group["rules"])
    if replicas != 2 or requests < 1 or not healthy:
        raise RuntimeError(f"targets up={replicas}, successful requests={requests}, healthy rule={healthy}")
    print(f"Verified {revision}: two replicas scraped, {requests:g} successful GETs, alert rule healthy.")


if __name__ == "__main__":
    expected, = sys.argv[1:]
    deadline = time.monotonic() + 90
    while True:
        try:
            verify(expected)
            break
        except (RuntimeError, subprocess.CalledProcessError) as error:
            if time.monotonic() >= deadline:
                raise
            print(error, flush=True)
            time.sleep(3)
