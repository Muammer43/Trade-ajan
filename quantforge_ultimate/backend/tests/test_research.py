"""Research pipeline tests: overfitting control, hypotheses, Monte Carlo, scoring, regimes, adaptive."""
import numpy as np
import pytest

from app.engine import regime_engine
from app.models.entities import ResearchRun, Strategy, StrategyVersion
from app.providers.base import Candle, CandleSeries
from app.research import monte_carlo, scoring, stats
from app.research.hypothesis_generator import generate
from app.research.overfitting_detector import deflated_sharpe


def random_walk(n=4000, seed=1, symbol="BTCUSDT"):
    rng = np.random.default_rng(seed)
    p = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    t0 = 1_700_000_000 // 3600 * 3600
    cs = []
    for i in range(n):
        o = p[i - 1] if i else p[0]
        c = p[i]
        cs.append(Candle(t0 + i * 3600, o, max(o, c) * 1.001, min(o, c) * 0.999, c, 10.0))
    return CandleSeries.from_candles(symbol, "1h", "test", cs)


def test_benjamini_hochberg():
    assert stats.benjamini_hochberg([0.001, 0.04, 0.03, 0.9]) == [True, False, False, False] or \
        stats.benjamini_hochberg([0.001, 0.04, 0.03, 0.9])[0] is True
    assert stats.benjamini_hochberg([0.2, 0.5]) == [False, False]


def test_random_walk_yields_few_significant_hypotheses():
    hyps = generate(random_walk(seed=3))
    sig = [h for h in hyps if h.significant and h.kind not in ("volatility_clustering",)]
    assert len(hyps) > 20
    assert len(sig) <= 2  # BH-controlled false discoveries on pure noise


def test_variance_ratio_detects_trend_and_reversion():
    rng = np.random.default_rng(0)
    e = rng.normal(size=5000)
    ar_pos = np.zeros(5000)
    for i in range(1, 5000):
        ar_pos[i] = 0.3 * ar_pos[i - 1] + e[i]
    vr, z = stats.variance_ratio(ar_pos, 4)
    assert vr > 1.2 and z > 3
    vr2, z2 = stats.variance_ratio(-np.diff(e), 4)  # MA(1) negative autocorrelation
    assert vr2 < 1 and z2 < -3


def test_deflated_sharpe_penalises_many_trials():
    rng = np.random.default_rng(1)
    rs = list(rng.normal(0.08, 1, 200))
    one = deflated_sharpe(rs, 1)["dsr"]
    many = deflated_sharpe(rs, 1000)["dsr"]
    assert many < one


def test_monte_carlo_outputs():
    mc = monte_carlo.simulate([1, -1, 2, -1, -1, 1.5, -1, 2, -1, 1] * 5, 0.01, runs=200)
    assert mc["runs"] == 200 and 0 <= mc["prob_loss"] <= 1 and mc["max_dd_p95"] >= mc["max_dd_median"]
    assert monte_carlo.simulate([1, 2], 0.01)["reliable"] is False


def test_gate_inconclusive_when_sample_small():
    ev = {"oos": {"total_trades": 12, "expectancy_r": 0.5, "profit_factor": 2.0, "max_drawdown": 0.02}}
    status, reasons = scoring.gate(ev)
    assert status == "inconclusive" and any("12 out-of-sample" in r for r in reasons)


def test_gate_rejects_and_win_rate_is_not_a_score_component():
    ev = {"oos": {"total_trades": 100, "expectancy_r": -0.1, "profit_factor": 0.8, "max_drawdown": 0.05,
                  "win_rate": 0.9}}
    assert scoring.gate(ev)[0] == "rejected"
    assert "win_rate" not in scoring.DEFAULT_WEIGHTS


def test_discovery_on_noise_validates_nothing(db):
    from app.engine import data_engine
    from app.engine.discovery_engine import run_discovery

    s = random_walk(n=3000, seed=8)
    data_engine.store_candles(db, "BTCUSDT", "1h", "binance_public", s.to_candles())
    run = ResearchRun(id="RUN-noise", kind="discovery", symbol="BTCUSDT", timeframe="1h",
                      budget={"max_evaluations": 60, "max_seconds": 60, "candidates": 2, "wf_budget": 4,
                              "wf_folds": 2, "population": 10, "generations": 3, "mc_runs": 100})
    db.add(run)
    db.flush()
    summary = run_discovery(db, run)
    assert summary["counts"]["validated"] == 0
    rows = db.query(Strategy).all()
    assert all(r.status in ("rejected", "inconclusive") for r in rows)
    # failures are kept with reasons (research memory)
    for r in rows:
        v = db.query(StrategyVersion).filter_by(strategy_id=r.id).one()
        assert v.failure_reasons


def regime_switching(n=4000, seed=2):
    """Alternating trending and mean-reverting / quiet blocks."""
    rng = np.random.default_rng(seed)
    r = []
    for b in range(n // 200):
        if b % 2 == 0:
            r += list(rng.normal(0.0015, 0.004, 200))  # trend
        else:
            r += list(rng.normal(0, 0.0015, 200))  # quiet range
    p = 100 * np.exp(np.cumsum(r))
    t0 = 1_700_000_000 // 3600 * 3600
    cs = [Candle(t0 + i * 3600, p[i - 1] if i else p[0], max(p[i], p[i - 1]) * 1.0005,
                 min(p[i], p[i - 1]) * 0.9995, p[i], 1.0) for i in range(len(p))]
    return CandleSeries.from_candles("BTCUSDT", "1h", "test", cs)


def test_regime_classifier_has_positive_skill_on_switching_data():
    s = regime_switching()
    params = regime_engine.calibrate(s.slice(0, 2400))
    acc = regime_engine.evaluate_accuracy(s.slice(2300, len(s)), params)
    assert acc["accuracy"] is not None and acc["skill"] > 0.05


def test_regime_labels_and_confidence_range(demo_series):
    s = demo_series(n=1500)
    params = regime_engine.calibrate(s)
    labels, conf, _ = regime_engine.classify(s, params)
    valid = [lab for lab in labels if lab != "unknown"]
    assert set(valid) <= set(regime_engine.REGIMES)
    assert ((conf >= 0) & (conf <= 1)).all()
    assert (conf[labels == "transition"] <= 0.3).all()


def test_adaptive_never_selects_unvalidated(demo_db):
    from app.engine import adaptive_engine
    from app.engine.strategy_engine import FAMILIES, dna_hash, dna_vector

    p = FAMILIES["mean_reversion"].defaults()
    for sid, status in (("STR-A", "candidate"), ("STR-B", "rejected"), ("STR-C", "validated")):
        demo_db.add(Strategy(id=sid, name=sid, family="mean_reversion", symbol="XAUUSD", timeframe="1h", status=status,
                             is_demo=True, dna_hash=dna_hash("mean_reversion", p), dna_vector=dna_vector("mean_reversion", p)))
        demo_db.add(StrategyVersion(strategy_id=sid, version=1, params=p, metrics={"oos": {"expectancy_r": 0.5}},
                                    regime_performance={k: {"trades": 3, "expectancy_r": 1.0} for k in regime_engine.REGIMES}))
    demo_db.flush()
    d = adaptive_engine.select_strategy(demo_db, "XAUUSD", "1h")
    # STR-C is eligible by status but has only 3 regime trades -> skeptical prior refuses it
    assert d["chosen_strategy_id"] is None
    considered = {a["strategy_id"] for a in d["explanation"]["alternatives_not_chosen"]}
    assert considered == {"STR-C"}
    assert d["explanation"]["alternatives_not_chosen"][0]["reasons"]


def test_adaptive_selects_with_enough_evidence(demo_db):
    from app.engine import adaptive_engine
    from app.engine.strategy_engine import FAMILIES, dna_hash, dna_vector

    p = FAMILIES["momentum_persistence"].defaults()
    demo_db.add(Strategy(id="STR-G", name="good", family="momentum_persistence", symbol="XAUUSD", timeframe="1h",
                         status="validated", is_demo=True, dna_hash=dna_hash("momentum_persistence", p),
                         dna_vector=dna_vector("momentum_persistence", p)))
    demo_db.add(StrategyVersion(strategy_id="STR-G", version=1, params=p, metrics={"oos": {"expectancy_r": 0.4}},
                                regime_performance={k: {"trades": 200, "expectancy_r": 0.4} for k in regime_engine.REGIMES}))
    demo_db.flush()
    d = adaptive_engine.select_strategy(demo_db, "XAUUSD", "1h")
    assert d["chosen_strategy_id"] == "STR-G" and 0 < d["confidence"] <= 1
    assert d["explanation"]["method"] and d["explanation"]["data_used"]["is_demo"] is True


def test_strategy_dna_similarity():
    from app.engine.strategy_engine import FAMILIES, dna_hash, dna_similarity, dna_vector

    p = FAMILIES["mean_reversion"].defaults()
    q = dict(p, z_entry=p["z_entry"] + 0.01)
    assert dna_hash("mean_reversion", p) == dna_hash("mean_reversion", q)
    assert dna_similarity("mean_reversion", dna_vector("mean_reversion", p), "mean_reversion",
                          dna_vector("mean_reversion", q)) > 0.99
    assert dna_similarity("mean_reversion", [0.1], "momentum_persistence", [0.1]) == 0.0


@pytest.mark.parametrize("text,sym,tf", [
    ("XAUUSD 15 dakikalık grafikte yüksek volatilite dönemlerinde daha düşük drawdown ile çalışan stratejiler araştır",
     "XAUUSD", "15m"),
    ("bitcoin 4h momentum", "BTCUSDT", "4h"),
])
def test_autopilot_parser(text, sym, tf):
    from app.research.autopilot import parse_goal

    g = parse_goal(text)
    assert g["symbol"] == sym and g["timeframe"] == tf
    if "volatilite" in text:
        assert "high_volatility" in g["regimes"] and g["objective"] == "low_drawdown"
