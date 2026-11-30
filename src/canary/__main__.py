"""Command line for Pomerado Canary."""

from __future__ import annotations

import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from canary.dashboard import ROOT, build
from canary.runner import execute
from canary.xpost import write as write_xpost


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="canary", description="Read-only Pomerado monitor")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Record a rotation")
    run.add_argument("--mode", choices=("recorded", "sim", "live"), required=True)
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--repeats", type=int, default=2)
    run.add_argument("--max-live", type=int, default=1)
    run.add_argument("--log", type=Path, default=ROOT / "data" / "runs.jsonl")

    sub.add_parser("dashboard", help="Write docs/index.html and data/summary.json")
    sub.add_parser("xpost", help="Write X_POST.md from data/summary.json")

    serve = sub.add_parser("serve", help="Serve the static dashboard")
    serve.add_argument("--port", type=int, default=47321)
    serve.add_argument("--host", default="0.0.0.0")

    args = parser.parse_args(argv)
    if args.command == "run":
        records = execute(args.mode, args.log, seed=args.seed, max_live=args.max_live, repeats=args.repeats)
        print(json.dumps({"mode": args.mode, "wrote": len(records), "log": str(args.log)}))
        return
    if args.command == "dashboard":
        path = build()
        print(path)
        return
    if args.command == "xpost":
        print(write_xpost())
        return
    if args.command == "serve":
        directory = ROOT / "docs"

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(directory), **k)

        server = ThreadingHTTPServer((args.host, args.port), Handler)
        print(f"http://127.0.0.1:{args.port}")
        server.serve_forever()


if __name__ == "__main__":
    main()
