"""Bounded UI GET traffic for the approved production HPA test.

Start a local port-forward to the production UI before running this script.
The baseline profile sends at most five requests per second. The ramp profile
increases from 10 to 25 and then at most 50 requests per second.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import argparse
import http.client
import json
import statistics
import time
import urllib.error
import urllib.request
import uuid


URL = "http://127.0.0.1:18083/"
DURATION_SECONDS = 180
REQUEST_TIMEOUT_SECONDS = 5
SLOW_RESPONSE_SECONDS = 2.5
MAX_CONSECUTIVE_SLOW = 3
COOKIE = f"SESSIONID={uuid.uuid4()}"


def get_home_page():
    started = time.monotonic()
    request = urllib.request.Request(
        URL,
        headers={"Cookie": COOKIE, "User-Agent": "LoreonPay-Synthetic-HPA-Test/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            response.read()
            return response.status, time.monotonic() - started, ""
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        return None, time.monotonic() - started, str(error)


def main(profile="baseline", save_result=True):
    started_at = datetime.now().astimezone()
    start = time.monotonic()
    end = start + DURATION_SECONDS
    next_request = start
    next_report = start + 15
    pending = {}
    latencies = []
    completed = 0
    slow_in_a_row = 0
    stop_reason = "completed"
    error_detail = ""
    last_report = start
    last_report_count = 0
    max_observed_rate = 0.0
    max_in_flight = 60 if profile == "ramp-50" else 4

    print(f"Starting {DURATION_SECONDS}s test: GET /, profile {profile}, max {max_in_flight} in flight.", flush=True)
    print("Stop on any failed request, three slow responses, or three requests in flight beyond 2.5s.", flush=True)

    with ThreadPoolExecutor(max_workers=max_in_flight) as executor:
        try:
            while time.monotonic() < end and stop_reason == "completed":
                now = time.monotonic()
                for future in list(pending):
                    if not future.done():
                        continue
                    pending.pop(future)
                    status, latency, error = future.result()
                    completed += 1
                    latencies.append(latency)
                    if status != 200:
                        stop_reason = "request_failed"
                        error_detail = error or f"HTTP {status}"
                        break
                    slow_in_a_row = slow_in_a_row + 1 if latency > SLOW_RESPONSE_SECONDS else 0
                    if slow_in_a_row >= MAX_CONSECUTIVE_SLOW:
                        stop_reason = "response_time_limit"
                        break

                if stop_reason != "completed":
                    break
                if sum(now - launched > SLOW_RESPONSE_SECONDS for launched in pending.values()) >= MAX_CONSECUTIVE_SLOW:
                    stop_reason = "response_time_limit"
                    error_detail = "Three concurrent requests exceeded 2.5 seconds."
                    break
                elapsed = now - start
                if profile == "ramp-50":
                    target_rate = 10 if elapsed < 30 else 25 if elapsed < 60 else 50
                else:
                    target_rate = 5
                if now >= next_request:
                    if len(pending) < max_in_flight:
                        pending[executor.submit(get_home_page)] = now
                    next_request = now + 1 / target_rate
                if now >= next_report:
                    average = statistics.fmean(latencies) * 1000 if latencies else 0
                    observed_rate = (completed - last_report_count) / (now - last_report)
                    max_observed_rate = max(max_observed_rate, observed_rate)
                    print(f"{elapsed:.0f}s: target {target_rate}/s, completed {observed_rate:.1f}/s in last 15s, total {completed}, mean {average:.0f} ms, in flight {len(pending)}", flush=True)
                    last_report = now
                    last_report_count = completed
                    next_report = now + 15
                time.sleep(0.002)
        except KeyboardInterrupt:
            stop_reason = "interrupted"

        for future in pending:
            status, latency, error = future.result()
            completed += 1
            latencies.append(latency)
            if status != 200 and stop_reason == "completed":
                stop_reason = "request_failed"
                error_detail = error or f"HTTP {status}"

    elapsed = time.monotonic() - start
    sorted_ms = sorted(value * 1000 for value in latencies)
    result = {
        "started_at": started_at.isoformat(timespec="seconds"),
        "target": "production/ui via local port-forward",
        "path": "/",
        "planned_seconds": DURATION_SECONDS,
        "elapsed_seconds": round(elapsed, 1),
        "profile": profile,
        "maximum_requests_per_second": 50 if profile == "ramp-50" else 5,
        "maximum_concurrent_requests": max_in_flight,
        "highest_observed_15_second_rate": round(max_observed_rate, 1),
        "completed_requests": completed,
        "mean_ms": round(statistics.fmean(sorted_ms), 1) if sorted_ms else None,
        "p95_ms": round(sorted_ms[min(len(sorted_ms) - 1, int(len(sorted_ms) * 0.95))], 1) if sorted_ms else None,
        "max_ms": round(max(sorted_ms), 1) if sorted_ms else None,
        "stop_reason": stop_reason,
        "error_detail": error_detail,
    }
    print(json.dumps(result, indent=2), flush=True)
    if save_result:
        result_dir = Path(__file__).resolve().parents[3] / ".local-notes"
        result_dir.mkdir(exist_ok=True)
        result_file = result_dir / f"hpa-ui-result-{started_at:%Y%m%d-%H%M%S}.json"
        result_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"Result saved locally to {result_file}", flush=True)
    return 0 if stop_reason == "completed" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("baseline", "ramp-50"), default="baseline")
    raise SystemExit(main(parser.parse_args().profile))
