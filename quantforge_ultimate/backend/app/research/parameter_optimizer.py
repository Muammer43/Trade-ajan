"""Parameter optimisation within one family.

Uses Optuna's TPE sampler when Optuna is installed (it is pure Python and
works on Termux); otherwise falls back to random search + coordinate
refinement. Either way the objective is evaluated on the TRAINING segment only.
"""
from __future__ import annotations

import random
from typing import Callable

from app.engine.strategy_engine import Family

try:  # pragma: no cover - optional
    import optuna  # type: ignore

    optuna.logging.set_verbosity(optuna.logging.WARNING)
except Exception:  # pragma: no cover
    optuna = None


def optimize(family: Family, objective: Callable[[dict], float], *, budget: int = 40, seed: int = 0,
             fixed: dict | None = None, use_optuna: bool = True) -> tuple[dict, float, int]:
    """Returns (best_params, best_score, evaluations)."""
    fixed = fixed or {}
    if optuna is not None and use_optuna:
        def _obj(trial):
            p = {}
            for prm in family.all_params:
                if prm.name in fixed:
                    p[prm.name] = fixed[prm.name]
                elif prm.kind == "int":
                    p[prm.name] = trial.suggest_int(prm.name, int(prm.low), int(prm.high))
                elif prm.kind == "float":
                    p[prm.name] = trial.suggest_float(prm.name, prm.low, prm.high)
                else:
                    p[prm.name] = trial.suggest_categorical(prm.name, list(prm.choices))
            p.update({k: v for k, v in fixed.items() if k not in p})
            return objective(p)

        study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
        study.optimize(_obj, n_trials=budget, show_progress_bar=False)
        best = {**study.best_params, **fixed}
        for prm in family.all_params:
            best[prm.name] = prm.clip(best[prm.name])
        return best, float(study.best_value), budget

    rng = random.Random(seed)
    best_p, best_s, evals = None, float("-inf"), 0
    for _ in range(max(1, budget * 2 // 3)):
        p = {**family.sample(rng), **fixed}
        s = objective(p)
        evals += 1
        if s > best_s:
            best_p, best_s = p, s
    while evals < budget and best_p is not None:
        prm = rng.choice(family.all_params)
        if prm.name in fixed:
            evals += 1
            continue
        cand = dict(best_p)
        cand[prm.name] = prm.mutate(best_p[prm.name], rng, 0.1)
        s = objective(cand)
        evals += 1
        if s > best_s:
            best_p, best_s = cand, s
    return best_p or family.defaults(), best_s, evals
