"""Genetic strategy search with diversity preservation and research memory.

* Fitness is measured on the TRAINING segment only.
* Fitness sharing: a genome's fitness is divided by its niche count (how many
  population members share its structural DNA), so the population cannot
  collapse into thousands of near-identical variants.
* Memory: genomes whose DNA matches previously REJECTED strategies are
  penalised, so known-bad ideas are not regenerated.
* Early stopping on stagnation, plus hard evaluation / wall-clock budgets.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Callable

from app.engine.strategy_engine import FAMILIES, dna_hash, dna_similarity, dna_vector


@dataclass
class Genome:
    family: str
    params: dict
    fitness: float | None = None
    raw_fitness: float | None = None
    metrics: dict = field(default_factory=dict)

    @property
    def dna(self) -> str:
        return dna_hash(self.family, self.params)

    @property
    def vector(self) -> list[float]:
        return dna_vector(self.family, self.params)


@dataclass
class GAConfig:
    population: int = 24
    generations: int = 8
    elite: int = 3
    tournament: int = 3
    mutation_rate: float = 0.3
    crossover_rate: float = 0.6
    patience: int = 3
    max_evaluations: int = 300
    max_seconds: float = 300.0
    niche_threshold: float = 0.85
    failed_penalty: float = 1.0
    seed: int = 1


def _crossover(a: Genome, b: Genome, rng: random.Random) -> Genome:
    if a.family != b.family:
        return Genome(a.family, dict(a.params))
    child = {}
    for prm in FAMILIES[a.family].all_params:
        child[prm.name] = a.params[prm.name] if rng.random() < 0.5 else b.params[prm.name]
    for k in ("aux_symbol",):
        if k in a.params:
            child[k] = a.params[k]
    return Genome(a.family, child)


def _mutate(g: Genome, rng: random.Random, rate: float) -> Genome:
    p = dict(g.params)
    for prm in FAMILIES[g.family].all_params:
        if rng.random() < rate:
            p[prm.name] = prm.mutate(p[prm.name], rng, 0.15)
    return Genome(g.family, p)


def run(seeds: list[Genome], evaluate: Callable[[Genome], tuple[float, dict]], cfg: GAConfig,
        failed_dna: set[str] | None = None, progress: Callable[[float, str], None] | None = None,
        should_stop: Callable[[], bool] | None = None) -> dict:
    rng = random.Random(cfg.seed)
    failed_dna = failed_dna or set()
    cache: dict[tuple, tuple[float, dict]] = {}
    evals = 0
    t0 = time.monotonic()
    families = sorted({g.family for g in seeds})
    pop: list[Genome] = list(seeds)
    while len(pop) < cfg.population and families:
        fam = rng.choice(families)
        template = next(g for g in seeds if g.family == fam)
        extra = {k: v for k, v in template.params.items() if k not in {p.name for p in FAMILIES[fam].all_params}}
        pop.append(Genome(fam, {**FAMILIES[fam].sample(rng), **extra}))
    history = []
    best_seen: dict[str, Genome] = {}
    stagnant = 0
    best_score = float("-inf")
    stop_reason = "generations"

    def budget_left() -> bool:
        return evals < cfg.max_evaluations and time.monotonic() - t0 < cfg.max_seconds

    for gen in range(cfg.generations):
        for g in pop:
            if g.raw_fitness is not None:
                continue
            key = (g.family, tuple(sorted((k, str(v)) for k, v in g.params.items())))
            if key in cache:
                g.raw_fitness, g.metrics = cache[key]
                continue
            if not budget_left() or (should_stop and should_stop()):
                g.raw_fitness, g.metrics = float("-inf"), {}
                continue
            g.raw_fitness, g.metrics = evaluate(g)
            cache[key] = (g.raw_fitness, g.metrics)
            evals += 1
        vecs = [(g.family, g.vector) for g in pop]
        for g, (fam, vec) in zip(pop, vecs):
            niche = sum(1 for f2, v2 in vecs if dna_similarity(fam, vec, f2, v2) >= cfg.niche_threshold)
            raw = g.raw_fitness if g.raw_fitness is not None else float("-inf")
            shared = raw / max(1, niche) if raw > 0 else raw * max(1, niche) ** 0.5
            if g.dna in failed_dna:
                shared -= cfg.failed_penalty
            g.fitness = shared
            if raw > float("-inf") and (g.dna not in best_seen or raw > (best_seen[g.dna].raw_fitness or -1e9)):
                best_seen[g.dna] = g
        pop.sort(key=lambda x: x.fitness if x.fitness is not None else float("-inf"), reverse=True)
        gen_best = max((g.raw_fitness for g in pop if g.raw_fitness is not None), default=float("-inf"))
        uniq = len({g.dna for g in pop})
        history.append({"generation": gen, "best_raw_fitness": round(gen_best, 4) if gen_best > -1e9 else None,
                        "unique_dna": uniq, "evaluations": evals})
        if progress:
            progress((gen + 1) / cfg.generations, f"generation {gen + 1}: best {gen_best:.3f}, {uniq} unique DNA")
        if gen_best > best_score + 1e-6:
            best_score, stagnant = gen_best, 0
        else:
            stagnant += 1
        if stagnant >= cfg.patience:
            stop_reason = "early_stopping"
            break
        if not budget_left():
            stop_reason = "budget"
            break
        if should_stop and should_stop():
            stop_reason = "cancelled"
            break
        nxt = pop[: cfg.elite]
        while len(nxt) < cfg.population:
            def pick() -> Genome:
                cands = rng.sample(pop, min(cfg.tournament, len(pop)))
                return max(cands, key=lambda x: x.fitness if x.fitness is not None else float("-inf"))
            a = pick()
            child = _crossover(a, pick(), rng) if rng.random() < cfg.crossover_rate else Genome(a.family, dict(a.params))
            child = _mutate(child, rng, cfg.mutation_rate)
            # immigrants keep exploring other families
            if rng.random() < 0.1 and families:
                fam = rng.choice(families)
                template = next(g for g in seeds if g.family == fam)
                extra = {k: v for k, v in template.params.items() if k not in {p.name for p in FAMILIES[fam].all_params}}
                child = Genome(fam, {**FAMILIES[fam].sample(rng), **extra})
            nxt.append(child)
        pop = nxt
    ranked = sorted(best_seen.values(), key=lambda g: g.raw_fitness or float("-inf"), reverse=True)
    return {"ranked": ranked, "evaluations": evals, "history": history, "stop_reason": stop_reason,
            "seconds": round(time.monotonic() - t0, 2), "unique_dna_evaluated": len(best_seen)}
