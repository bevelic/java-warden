"""A successful fixture must never be counted as a successful live-agent task."""

import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "pilot", Path(__file__).resolve().parents[1] / "tools/pilot.py"
)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


def row(**overrides):
    return {
        "schema": 1,
        "client": "client-a",
        "shape": "cli",
        "version": "1.0",
        "model": "model-a",
        "evidence": "native_fixture",
        "scenario": pilot.SCENARIOS[0],
        "group": "warden",
        "trial": 1,
        "outcome": "success",
        **overrides,
    }


class Pilot(unittest.TestCase):
    def test_matrix_complete_and_missing_explicit(self):
        rows = [
            row(scenario=scenario, group=group, trial=trial)
            for scenario in pilot.SCENARIOS
            for group in pilot.GROUPS
            for trial in (1, 2, 3)
        ]
        result = pilot.summarize(rows)
        self.assertTrue(result["complete"])
        self.assertEqual(result["reports"][0]["observed"], 54)
        partial = pilot.summarize(rows[:-1])
        self.assertFalse(partial["complete"])
        self.assertEqual(len(partial["reports"][0]["missing"]), 1)
        self.assertFalse(pilot.summarize([])["complete"])
        rows[-1] = {**rows[-1], "outcome": "not_observed"}
        unexecuted = pilot.summarize(rows)
        self.assertFalse(unexecuted["complete"])
        self.assertEqual(len(unexecuted["reports"][0]["unexecuted"]), 1)

    def test_evidence_and_shapes_never_mix(self):
        result = pilot.summarize(
            [
                row(),
                row(evidence="live"),
                row(shape="desktop"),
                row(version="2.0"),
                row(model="model-b"),
            ]
        )
        self.assertEqual(len(result["reports"]), 5)
        self.assertTrue(all(len(r["missing"]) == 53 for r in result["reports"]))

    def test_blocked_denominator_and_unknown_metrics(self):
        result = pilot.summarize(
            [row(outcome="blocked"), row(trial=2), row(trial=3, outcome="cancelled")]
        )["reports"][0]["groups"]["warden"]
        self.assertEqual(result["success"], {"yes": 1, "denominator": 2})
        self.assertIsNone(result["input_tokens"]["sum"])
        self.assertEqual(result["input_tokens"]["unknown"], 3)
        self.assertEqual(result["first_pass"]["unknown"], 2)

    def test_invalid_and_sensitive_fields_rejected(self):
        for override in (
            {"prompt": "private"},
            {"client": "/Users/person"},
            {"first_pass": "yes"},
            {"extra_requests": -1},
            {"false_delivery": True},
            {"first_pass": True, "outcome": "failure"},
            {"trial": True},
            {"group": "other"},
        ):
            with (
                self.subTest(override=override),
                self.assertRaises((ValueError, TypeError)),
            ):
                pilot.summarize([row(**override)])
        with self.assertRaises(ValueError):
            pilot.summarize([row(), row()])
