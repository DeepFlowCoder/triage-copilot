"""`triage-demo`: serve the app, rebuild examples, build the static site, upload, smoke-test."""

from __future__ import annotations

import argparse
import sys


def cmd_serve(args) -> int:
    from pathlib import Path

    from triage_copilot.demo.app import main as serve

    serve(Path(args.review_log) if args.review_log else None)
    return 0


def cmd_precompute(_args) -> int:
    from triage_copilot.demo import examples

    print(f"wrote {examples.write()} examples to {examples.EXAMPLES_JSONL}")
    return 0


def cmd_upload(args) -> int:
    from google.cloud import bigquery

    from triage_copilot.agent.index import load_index
    from triage_copilot.demo.bigquery import expire_usage_partitions, upload_cases

    client = bigquery.Client(project=args.project)
    rows = upload_cases(client, args.project, args.dataset, load_index())
    print(f"{args.project}.{args.dataset}.cases holds {rows} cases")
    days = expire_usage_partitions(client, args.project, args.dataset)
    print(f"{args.project}.{args.dataset}.live_usage deletes each day's rows after {days} days")
    return 0


def cmd_smoke(args) -> int:
    from triage_copilot.demo import smoke

    problems = smoke.run(args.url, args.timeout)
    for p in problems:
        print(f"FAIL {p}", file=sys.stderr)
    print("smoke test passed" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0


def cmd_site(args) -> int:
    from pathlib import Path

    from triage_copilot.demo import site

    print(f"wrote {site.build(Path(args.out), picture=args.picture)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="triage-demo", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sv = sub.add_parser("serve", help="run the app on $PORT")
    sv.add_argument(
        "--review-log",
        help="append the Bandeja's correction log to this file, so a team shares one inbox; "
        "the page has no sign-in, so use it only on a company's internal network",
    )
    sv.set_defaults(fn=cmd_serve)
    sub.add_parser("precompute", help="rebuild data/demo_examples.jsonl").set_defaults(
        fn=cmd_precompute
    )
    up = sub.add_parser(
        "upload",
        help="load the index's cases and embeddings into BigQuery and set live_usage's retention",
    )
    up.add_argument("--project", required=True)
    up.add_argument("--dataset", required=True)
    up.set_defaults(fn=cmd_upload)
    sm = sub.add_parser("smoke", help="check a running app over HTTP")
    sm.add_argument("url")
    sm.add_argument("--timeout", type=float, default=30.0)
    sm.set_defaults(fn=cmd_smoke)
    st = sub.add_parser("site", help="build the static GitHub Pages copy of the demo")
    st.add_argument("--out", default="site")
    st.add_argument(
        "--picture", action="store_true", help="also render the Bandeja screenshot (needs Chrome)"
    )
    st.set_defaults(fn=cmd_site)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
