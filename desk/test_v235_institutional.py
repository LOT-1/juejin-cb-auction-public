# coding=utf-8
"""机构级最小能力栈的离线回归：风险、容量、衰减监控与研究门控。"""
import math
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import institutional_capacity as capacity
import institutional_gate as gate
import institutional_monitor as monitor
import institutional_risk as risk


class TestPortfolioRisk(unittest.TestCase):
    def test_risk_parity_inverse_vol(self):
        cov = pd.DataFrame([[0.01, 0.0], [0.0, 0.04]], index=["a", "b"], columns=["a", "b"])
        w = risk.risk_parity_weights(cov)
        self.assertAlmostEqual(float(w.sum()), 1.0, places=6)
        self.assertAlmostEqual(float(w[0]), 2.0 / 3.0, places=2)

    def test_report_risk_contributions_sum(self):
        rng = np.random.default_rng(7)
        n = 300
        x = rng.normal(0, 0.01, n)
        df = pd.DataFrame({
            "a": x + rng.normal(0, 0.002, n),
            "b": 0.3 * x + rng.normal(0, 0.006, n),
        }, index=pd.bdate_range("2024-01-01", periods=n))
        rep = risk.build_report(df, weights=[0.5, 0.5], target_vol=0.08)
        self.assertAlmostEqual(sum(rep["current"]["risk"]["pct"]), 1.0, places=4)
        self.assertAlmostEqual(sum(rep["risk_parity"]["risk"]["pct"]), 1.0, places=4)
        self.assertLessEqual(rep["current"]["vol_target"]["gross_exposure"], 1.0 + 1e-9)
        self.assertIn("worst_20d", rep["stress"])

    def test_equal_weights(self):
        df = pd.DataFrame({"a": [0.01, -0.01, 0.02], "b": [0.0, 0.01, -0.01]})
        rep = risk.build_report(df)
        self.assertEqual(rep["current"]["weights"], [0.5, 0.5])


class TestExecutionCapacity(unittest.TestCase):
    def _frame(self):
        rng = np.random.default_rng(11)
        rows = []
        dates = pd.bdate_range("2025-01-01", periods=40)
        for i, d in enumerate(dates):
            side = "buy" if i % 2 == 0 else "sell"
            sign = 1 if side == "buy" else -1
            sigma = 0.015 + 0.005 * rng.random()
            p = 0.002 + 0.008 * rng.random()
            signal = 100.0
            slippage = 2.0 + 0.8 * 10000.0 * sigma * math.sqrt(p)
            fill = signal * (1 + sign * slippage / 10000.0)
            adv = 1_000_000.0
            qty = adv * p
            rows.append({
                "date": d, "strategy": "cb_auction", "symbol": "SYN",
                "side": side, "signal_price": signal, "fill_price": fill,
                "filled_qty": qty, "order_qty": qty * 1.05,
                "adv20": adv, "vol20": sigma,
            })
        return pd.DataFrame(rows)

    def test_slippage_and_capacity(self):
        df = self._frame()
        rep = capacity.analyze(df, target_participation=0.02, gross_edge_bp=10)
        s = rep["summary"]["overall"]
        self.assertGreater(s["slippage_bps_mean"], 0)
        self.assertAlmostEqual(s["fill_rate_mean"], 1 / 1.05, places=6)
        self.assertAlmostEqual(rep["impact_model"]["alpha"], 0.8, places=2)
        cap = rep["capacity"]["ALL"]
        self.assertGreater(cap["capacity_conservative"], 0)
        self.assertIn("capacity_curve", cap)
        self.assertEqual(len(cap["capacity_curve"]), 7)
        self.assertLess(cap["break_even_participation"], 10.0)


class TestAlphaMonitor(unittest.TestCase):
    def test_negative_drift_warns(self):
        rng = np.random.default_rng(3)
        r = pd.Series(rng.normal(-0.002, 0.01, 180))
        res = monitor.evaluate_sleeve(r)
        self.assertTrue(any("Sharpe" in w or "t统计量" in w or "CUSUM" in w for w in res["warnings"]))

    def test_positive_drift_quiet(self):
        rng = np.random.default_rng(4)
        r = pd.Series(rng.normal(0.002, 0.01, 300))
        res = monitor.evaluate_sleeve(r)
        self.assertFalse(any("Sharpe" in w for w in res["warnings"]))


class TestResearchGate(unittest.TestCase):
    def test_self_test(self):
        out = gate.self_test()
        self.assertEqual(out["good"]["gate"], "PASS")
        self.assertEqual(out["no_n_trials"]["gate"], "FAIL")
        self.assertEqual(out["noise"]["gate"], "FAIL")

    def test_clustered_t_unequal_cluster_sizes(self):
        ct = gate.clustered_t(np.array([100.0, 100.0, 100.0, 0.0, 0.0]),
                              np.array([1, 1, 1, 2, 3]))
        self.assertAlmostEqual(ct, 1.0, places=9)

    def test_ledger_summary(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("trial_id,date,hypothesis,script,n_trials_so_far,outcome\n")
            f.write("H1,2026-12-27,test,a.py,19,fail\n")
            path = f.name
        try:
            rep = gate.ledger_summary(path)
            self.assertEqual(rep["n_rows"], 1)
            self.assertEqual(rep["n_missing_fields"], 0)
            self.assertFalse(rep["historical_floor_ok"])
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)