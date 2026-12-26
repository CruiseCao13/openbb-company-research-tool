"""Synthetic, deterministic counterexamples for paired forecast evaluation."""
import json
import math
import unittest
from datetime import date, timedelta

from research.core.evaluation import evaluate


def row(day=0, ticker="X", realized=0.0, p=(.125, .125, .25, .5), **refs):
    origin = date(2000, 1, 1) + timedelta(days=day)
    return dict(origin=origin.isoformat(), start=(origin + timedelta(days=1)).isoformat(),
                end=(origin + timedelta(days=31)).isoformat(), ticker=ticker,
                realized_return=realized, probabilities=list(p),
                references=dict(uniform=[.25]*4, **refs))


class EvaluationTests(unittest.TestCase):
    def test_exact_cutoffs_and_proper_scores(self):
        for r, index, loss in [(-.100000000001, 0, 1), (-.1, 1, 1),
                               (0.0, 2, 0), (.1, 3, 0)]:
            with self.subTest(r=r):
                item = row(realized=r)
                out = evaluate([item])
                s = out["scores"]
                self.assertEqual(s["brier"], (.25 - loss)**2)
                self.assertAlmostEqual(s["log_loss"], -math.log(.25 if loss else .75))
                self.assertAlmostEqual(s["band_log_loss"], -math.log(item["probabilities"][index]))
                expected = ((.125 - (index == 0))**2 + (.25 - (index <= 1))**2
                            + (.5 - (index <= 2))**2) / 3
                self.assertAlmostEqual(s["rps"], expected)
                self.assertEqual(out["calibration"]["observed_rate"], loss)
                json.dumps(out, allow_nan=False)

    def test_paired_coverage_and_equal_date_means(self):
        # Two losses on day zero, one non-loss next day. Average daily errors,
        # not individual squared errors. The optional reference skips one loss.
        a = row(realized=-.02, history18=[.25]*4)
        b = row(0, "Y", -.03, [.25]*4, market=[.125, .125, .25, .5])
        c = row(1, history18=[.25]*4)
        out = evaluate([a, b, c])
        self.assertEqual(out, evaluate([b, c, a]))
        self.assertEqual(out["scores"]["brier"], ((.5625 + .25) / 2 + .0625) / 2)
        hist = out["comparisons"]["history18"]
        self.assertEqual((hist["rows"], hist["origins"], hist["coverage"]), (2, 2, 2/3))
        pair = hist["metrics"]["brier"]
        self.assertEqual(pair["model"], (.5625 + .0625)/2)
        self.assertEqual(pair["reference"], .25)
        self.assertEqual(pair["improvement"], -.0625)
        self.assertEqual(pair["skill"], -.25)
        self.assertEqual(pair["hac"]["n"], 1)
        self.assertIsNone(pair["hac"]["ci95"])
        self.assertEqual(out["comparisons"]["market"]["metrics"]["brier"]["model"], .25)
        self.assertAlmostEqual(out["calibration"]["observed_rate"], .5)

    def test_binned_murphy_identity_and_heterogeneous_forecasts(self):
        # Two distinct predictions share a bin. Raw and binned errors differ.
        out = evaluate([row(realized=-.2), row(1, p=[.125, .25, .5, .125])])
        cal = out["calibration"]
        self.assertEqual(len(cal["bins"]), 1)
        self.assertEqual(cal["bias"], .3125 - .5)
        self.assertEqual(cal["reliability"], (.3125-.5)**2)
        self.assertEqual(cal["uncertainty"], .25)
        self.assertEqual(cal["resolution"], 0)
        self.assertEqual(cal["binned_brier"], (.6875**2 + .3125**2)/2)
        self.assertNotEqual(cal["within_bin_difference"], 0)
        self.assertEqual(cal["binned_brier"] + cal["within_bin_difference"], out["scores"]["brier"])
        other = evaluate([row(), row(1, realized=-.1, p=[.5, .25, .125, .125])])
        self.assertEqual(other["calibration"]["resolution"], .25)
        self.assertEqual(other["calibration"]["within_bin_difference"], 0)

    def test_overlapping_windows_and_prespecified_subset(self):
        # No re-selection on a reference's coverage. Touching intervals qualify.
        rows = [row(0), row(29, pooled=[.25]*4), row(30), row(31)]
        out = evaluate(rows)
        self.assertEqual(out["nonoverlap_origins"], 2)
        pair = out["comparisons"]["pooled"]["metrics"]["brier"]
        self.assertEqual(pair["hac"]["n"], 0)
        self.assertIsNone(pair["hac"]["improvement"])
        many = evaluate([row(i) for i in range(200)])
        self.assertEqual(many["nonoverlap_origins"], 7)
        hac = many["comparisons"]["uniform"]["metrics"]["rps"]["hac"]
        self.assertEqual(hac["status"], "INSUFFICIENT_PERIODS")
        self.assertIsNone(hac["ci95"])

    def test_hac_known_alternating_differences(self):
        # +/- .25 about the mean. For 30 periods L=3. Bartlett autocovariance
        # numerators are 30, -29, 28, -27 times .25 squared.
        rows = [row(30*i, realized=-.01 if i%2 else .01) for i in range(30)]
        hac = evaluate(rows)["comparisons"]["uniform"]["metrics"]["brier"]["hac"]
        self.assertEqual(hac["status"], "DESCRIPTIVE")
        self.assertEqual((hac["n"], hac["lags"]), (30, 3))
        self.assertEqual(hac["improvement"], -.0625)
        radius = 1.959963984540054 * .25 * math.sqrt(30 + 2*(-29*.75 + 28*.5 - 27*.25)) / 30
        self.assertAlmostEqual(hac["ci95"][0], -.0625-radius)
        self.assertAlmostEqual(hac["ci95"][1], -.0625+radius)
        same = evaluate([row(30*i) for i in range(30)])
        flat = same["comparisons"]["uniform"]["metrics"]["brier"]["hac"]
        self.assertEqual(flat["status"], "NO_VARIATION")
        self.assertIsNone(flat["ci95"])

    def test_invalid_inputs_and_duplicates(self):
        bad = [dict(probabilities=[0, .25, .25, .5]), dict(probabilities=[.1]*4),
               dict(probabilities=[.25]*3), dict(probabilities=[False, .25, .25, .5]),
               dict(references={}), dict(references={"uniform": [.125, .125, .25, .5]}),
               dict(references={"uniform": [.25]*4, "bad": [math.nan]*4}),
               dict(realized_return=float("inf")), dict(realized_return=-1.1),
               dict(start="2000-01-01"), dict(end="2000-01-02"), dict(origin="1999-02-29")]
        for updates in bad:
            with self.subTest(changes=updates), self.assertRaises(ValueError):
                evaluate([dict(row(), **updates)])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evaluate([row(), row(realized=.01)])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            evaluate([row(), dict(row(ticker="Y"), end="2000-02-02")])
        self.assertEqual(evaluate([])["status"], "INSUFFICIENT_DATA")


def test_fixed_shrinkage_and_same_sample_comparisons():
    from research.core.evaluation import compare_models, shrink

    # An extreme short forecast is not sufficient to create a long-history candidate.
    primary = row(realized=-.03, history18=[.1, .2, .5, .2], peers18=[.2, .3, .3, .2])
    second = row(1, history18=[.25]*4)
    assert shrink(second["references"]) is None
    candidate = shrink(primary["references"])
    assert all(math.isclose(x, y) for x, y in zip(candidate, [.15, .25, .4, .2]))
    result = compare_models([primary, second])
    assert result["primary6"]["rows"] == 2
    challenger = result["shrink18"]
    assert challenger["rows"] == 1
    assert math.isclose(challenger["scores"]["brier"], .36)
    assert challenger["comparisons"]["primary6"]["metrics"]["brier"]["reference"] == .5625
    assert result["shrink18_coverage"] == .5


def test_expanding_reference_counts_only_known_nonoverlapping_outcomes():
    from research.core.evaluation import expanding_reference

    # A loss and a gain on day 0 count as one period. Day 1 overlaps.
    # Origin 901 coincides with the thirtieth target close.
    past = [row(0, realized=-.2), row(0, "Y", .2), row(1, realized=-.2)]
    past.extend(row(30*i, realized=0.) for i in range(1, 30))
    newer = [row(900), row(901), row(902)]
    frozen = expanding_reference(past + newer)
    assert "past_frequency" not in frozen[-3]["references"]
    ref = frozen[-2]["references"]["past_frequency"]
    assert ref == [1/32, .5/32, 29.5/32, 1/32]
    newer[1]["realized_return"] = -.5
    newer[2]["realized_return"] = -.2
    assert expanding_reference(past + newer)[-2]["references"]["past_frequency"] == ref
    assert "past_frequency" not in newer[1]["references"]
