"""Eval 2: cost per graph node for 3 common tasks, on one free and one paid model.

One row per LLM node and a TOTAL row per run. A free model costs $0, so theoretical_cost
shows what the same tokens would cost at the paid price (same model without ':free',
or the reference model from pricing_reference.json).
Output: evals/results/cost_eval.csv

Resumable: (task, model) runs that already succeeded in cost_eval.csv are kept and not run again.

Usage: python -m evals.cost_eval
"""
from agent import tools
from evals import common

COLUMNS = ["task", "model", "node", "tokens_in", "tokens_out", "price_in_per_m", "price_out_per_m",
           "actual_cost", "theoretical_cost", "error"]
TASKS = ["type", "home_work", "combo"]


def per_million(model: str) -> tuple[float | None, float | None]:
    p = tools.load_prices().get(model)
    return (round(p[0] * 1e6, 4), round(p[1] * 1e6, 4)) if p else (None, None)


def main() -> None:
    common.ensure_api_key()
    truth = common.load_truth()
    folder = common.demo_folder()
    models = (common.MODELS["free"] + common.MODELS["paid"])[:2]
    old = common.read_csv("cost_eval.csv")
    ok = {(r["task"], r["model"]) for r in old if r["node"] == "TOTAL" and not r["error"]}
    rows = []
    for task in TASKS:
        for model in models:
            if (task, model) in ok:
                rows += [r for r in old if (r["task"], r["model"]) == (task, model)]
                continue
            print(f"{task:<10} {model}", flush=True)
            price_in, price_out = per_million(model)
            try:
                run = common.run_dry(truth[task]["request"], folder, model)
            except Exception as exc:
                rows.append({"task": task, "model": model, "node": "TOTAL",
                             "error": f"{type(exc).__name__}: {exc}"[:200]})
                continue
            total = {"tokens_in": 0, "tokens_out": 0, "actual_cost": 0.0, "theoretical_cost": 0.0}
            for node, (tin, tout) in common.usage_by_node(run["values"]).items():
                actual, theoretical = tools.cost_of(model, tin, tout, common.REFERENCE_MODEL)
                row = {"task": task, "model": model, "node": node, "tokens_in": tin, "tokens_out": tout,
                       "price_in_per_m": price_in, "price_out_per_m": price_out,
                       "actual_cost": round(actual or 0.0, 6),
                       "theoretical_cost": round(theoretical or 0.0, 6)}
                rows.append(row)
                for k in total:
                    total[k] += row[k]
            rows.append({"task": task, "model": model, "node": "TOTAL", **total,
                         "price_in_per_m": price_in, "price_out_per_m": price_out,
                         "actual_cost": round(total["actual_cost"], 6),
                         "theoretical_cost": round(total["theoretical_cost"], 6)})
    print("Wrote", common.write_csv("cost_eval.csv", COLUMNS, rows))


if __name__ == "__main__":
    main()
