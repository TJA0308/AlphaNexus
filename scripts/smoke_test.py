"""Check a running stack: the database answers and a queued job gets processed.

The job asks for a ticker that does not exist, so it normally finishes as
"failed", whether or not the market data provider is reachable. Reaching any
finished state proves the API, the database and the worker are wired together.
"""

import json
import sys
import time
import urllib.error
import urllib.request

base = sys.argv[1]


def call(path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body else None
    request = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


for _ in range(60):
    try:
        call("/ready")
        break
    except (urllib.error.URLError, ConnectionError):
        time.sleep(1)
else:
    sys.exit("the API never became ready")

job = call("/walk-forward/jobs", {
    "ticker": "ZZZZZZ", "start": "1990-01-01", "end": "1991-01-01", "grid": [{}],
})
for _ in range(90):
    state = call(f"/jobs/{job['id']}")["status"]
    if state in ("succeeded", "failed"):
        print(f"job finished: {state}")
        break
    time.sleep(1)
else:
    sys.exit("the worker never finished the job")
