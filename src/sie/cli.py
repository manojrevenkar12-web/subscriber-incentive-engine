"""sie dev | heldout [--force REASON] | readme | export | register"""

from __future__ import annotations

import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="sie")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dev", help="run the dev seeds for every design")
    h = sub.add_parser("heldout", help="run the held-out seeds once, against configs/claims.json")
    h.add_argument("--force", default=None, help="reason for a second run; it is logged")
    sub.add_parser("readme", help="regenerate README.md and the console data from results/")
    e = sub.add_parser("export", help="train on one logging cohort and export the models and guard for the Go scorer")
    e.add_argument("--seed", type=int, default=1)
    r = sub.add_parser("register", help="log the exported models to MLflow and register them")
    r.add_argument("--tracking-uri", default=None)
    a = ap.parse_args()
    if a.cmd == "dev":
        from .lab.run import run_dev

        print(f"dev hash {run_dev()['hash']}")
    elif a.cmd == "heldout":
        from .lab.run import run_heldout

        out = run_heldout(a.force)
        print(f"{sum(c['held'] for c in out['claims'])}/{len(out['claims'])} claims held")
    elif a.cmd == "readme":
        from .lab.report import render

        render()
    elif a.cmd == "export":
        from .serving.export import export

        print(export(a.seed))
    elif a.cmd == "register":
        from .serving.registry import register

        print(register(a.tracking_uri))


if __name__ == "__main__":
    main()
