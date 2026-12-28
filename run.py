"""Compare four ways of setting up the same facility location problem on three solvers.

    python run.py                                      everything, 200 customers
    python run.py --solver highs --model strong
    python run.py --solver highs cbc --model weak weak+heuristic --customers 500

See README.md for the setup and the published results.
"""

import argparse
import csv
import sys
import time
from pathlib import Path

import pulp

from model import build_model, check_solution, read_orlib
from preparation import prepare
from solvers import (GAP, SOLVERS, available_solvers, disable_windows_throttling, make_solver,
                     read_report, remove_cbc_files, start_accepted)

ROOT = Path(__file__).resolve().parent
MODELS = ["weak", "strong", "weak+preprocessing", "weak+heuristic"]


def run(inst, model_name, solver_name, limit, folder, cbc_path=None):
    """One run. The time limit covers preparation and solving together."""
    bounds = start = heuristic_cost = None
    preparation = 0.0
    if "+" in model_name:
        begun = time.perf_counter()
        bounds, start, heuristic_cost = prepare(
            inst, model_name, pulp.HiGHS(msg=False, threads=1))
        preparation = time.perf_counter() - begun

    model, x, y = build_model(inst, strong=model_name == "strong", bounds=bounds)
    if start:
        opened, share = start
        for i in inst.facilities:
            y[i].varValue = 1.0 if i in opened else 0.0
            for j in inst.customers:
                x[i][j].varValue = float(share[i, j])

    folder.mkdir(parents=True, exist_ok=True)
    log_path = folder / f"{len(inst.d)}_{model_name}_{solver_name}.log"
    log_path.unlink(missing_ok=True)
    solver = make_solver(solver_name, max(1.0, limit - preparation) if preparation else limit,
                         log_path, cbc_path, start=start is not None)
    begun = time.perf_counter()
    try:
        model.solve(solver)
    finally:
        if start and solver_name == "cbc":
            remove_cbc_files(model)
    elapsed = time.perf_counter() - begun

    bound, nodes, version, seconds = read_report(solver_name, model, log_path)
    seconds = elapsed if seconds is None else seconds
    has_solution = all(y[i].varValue is not None for i in y)
    cost = check_solution(inst, x, y) if has_solution else None
    gap = max(0.0, (cost - bound) / cost) if cost is not None and bound is not None else None

    if has_solution and cost is None:
        status = "INVALID solution"  # breaks a constraint, do not use it
    elif gap is None:
        status = "no solution" if cost is None else "gap unknown"
    else:
        status = "optimal" if gap <= GAP * 1.01 else "time limit"
    return {
        "customers": len(inst.d),
        "model": model_name,
        "solver": solver_name,
        "version": version,
        "status": status,
        "total_seconds": round(preparation + seconds, 1),
        "preparation_seconds": round(preparation, 1),
        "cost": "" if cost is None else round(cost, 3),
        "lower_bound": "" if bound is None else round(bound, 3),
        "gap_percent": "" if gap is None else round(100 * gap, 4),
        "nodes": "" if nodes is None else nodes,
        "heuristic_cost": "" if heuristic_cost is None else round(heuristic_cost, 3),
        "start_accepted": "" if not start
        else "yes" if start_accepted(solver_name, log_path) else "no",
    }


def save(record, path):
    """Add one run to the CSV file. A repeated run replaces its old row."""
    key = ("customers", "model", "solver")
    rows = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as file:
            rows = [r for r in csv.DictReader(file) if any(r[k] != str(record[k]) for k in key)]
    rows.append({k: str(v) for k, v in record.items()})
    rows.sort(key=lambda r: (int(r["customers"]), MODELS.index(r["model"]),
                             SOLVERS.index(r["solver"])))
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(record))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--solver", nargs="+", choices=SOLVERS, help="default: all installed")
    parser.add_argument("--model", nargs="+", choices=MODELS, default=MODELS,
                        help="default: all four")
    parser.add_argument("--customers", type=int, default=200,
                        help="use the first N of the 1,000 customers (default: 200)")
    parser.add_argument("--time-limit", type=int, default=300, help="seconds per run")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "capa.txt")
    parser.add_argument("--output", type=Path, default=ROOT / "runs",
                        help="folder for results.csv and the solver logs (default: runs)")
    parser.add_argument("--cbc", help="path to another CBC program (default: the one in PuLP)")
    args = parser.parse_args()

    disable_windows_throttling()
    found = available_solvers(args.cbc)
    missing = [s for s in args.solver or SOLVERS if s not in found]
    if missing:
        sys.exit(f"Not installed: {', '.join(missing)}. Run: pip install -r requirements.txt")

    inst = read_orlib(args.data, customers=args.customers)
    print(f"{len(inst.f)} facilities, {len(inst.d)} customers, {args.time_limit} s per run\n")
    print(f"{'model':20}{'solver':8}{'seconds':>8}{'cost':>16}  result")
    for model_name in args.model:
        for solver_name in args.solver or found:
            print(f"{model_name:20}{solver_name:8}", end="", flush=True)
            r = run(inst, model_name, solver_name, args.time_limit, args.output, args.cbc)
            result = r["status"]
            if result == "time limit":
                result += f", gap {r['gap_percent']:.2f}%"
            if r["start_accepted"] == "no":
                result += " (the log does not show that the starting solution was used)"
            print(f"{r['total_seconds']:8.1f}{r['cost']:>16}  {result}", flush=True)
            save(r, args.output / "results.csv")
    print(f"\nTable: {args.output / 'results.csv'}")


if __name__ == "__main__":
    main()
