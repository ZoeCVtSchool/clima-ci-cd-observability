import argparse
import base64
import json
import os
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("event_type", choices=("ci_run", "deployment"))
    parser.add_argument("--result", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()

    required = ("OPENOBSERVE_URL", "OPENOBSERVE_ORG", "OPENOBSERVE_USER", "OPENOBSERVE_PASSWORD")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        print(f"Missing required OpenObserve configuration: {', '.join(missing)}", file=sys.stderr)
        return 2

    event = {
        "event_type": args.event_type,
        "result": args.result,
        "commit": args.commit,
        "branch": args.branch,
        "actor": args.actor,
        "run_id": args.run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if args.event_type == "deployment":
        event["target"] = "ec2"

    stream = quote(os.getenv("OPENOBSERVE_CI_STREAM", "ci_events"), safe="")
    organization = quote(os.environ["OPENOBSERVE_ORG"], safe="")
    url = f"{os.environ['OPENOBSERVE_URL'].rstrip('/')}/api/{organization}/{stream}/_json"
    credentials = f"{os.environ['OPENOBSERVE_USER']}:{os.environ['OPENOBSERVE_PASSWORD']}"
    authorization = base64.b64encode(credentials.encode()).decode()
    request = Request(
        url,
        data=json.dumps([event]).encode(),
        headers={
            "Authorization": f"Basic {authorization}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            if not 200 <= response.status < 300:
                print(f"OpenObserve rejected event with HTTP {response.status}", file=sys.stderr)
                return 1
            print(f"OpenObserve accepted {args.event_type} event ({args.result})")
    except (HTTPError, URLError, TimeoutError) as error:
        print(f"OpenObserve event submission failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
