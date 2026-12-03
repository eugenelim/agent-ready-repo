"""Independent checks for the synthetic Jira reporting intent, outside the runtime pack."""

from __future__ import annotations

import json
import unittest
from collections import defaultdict
from fractions import Fraction
from pathlib import Path


class ReportingFixture(unittest.TestCase):
    """Reconcile the story evidence and the scope totals specified in the intent."""

    def setUp(self) -> None:
        """Load the static snapshot without contacting a tracker."""
        self.data = json.loads(Path(__file__).with_name("stories.json").read_text("utf-8"))
        self.stories = self.data["stories"]

    def test_scope_membership_and_progress(self) -> None:
        """Check each scope by stable issue identity and count blocked open work."""
        scopes = defaultdict(set)
        for row in self.stories:
            identity = (self.data["site"], row["id"])
            for team in row["teams"]:
                self.assertIn(team, self.data["member_teams_at_snapshot"])
                for scope in ("V", f"V/{team}", f"V/{team}/{row['epic']}"):
                    scopes[scope].add(identity)
        expected = {
            "V": (5, 4, 1),
            "V/A": (3, 2, 1),
            "V/B": (3, 3, 0),
            "V/A/E1": (3, 2, 1),
            "V/B/E1": (1, 1, 0),
            "V/B/E2": (2, 2, 0),
        }
        self.assertEqual(set(scopes), set(expected))
        for scope, (total, completed, blocked) in expected.items():
            selected = [r for r in self.stories if (self.data["site"], r["id"]) in scopes[scope]]
            self.assertEqual(
                (
                    len(selected),
                    sum(r["status"] == "done" for r in selected),
                    sum(bool(r["blocker"]) for r in selected),
                ),
                (total, completed, blocked),
            )
        self.assertEqual(scopes["V/A"] & scopes["V/B"], {(self.data["site"], "101")})

    def test_recorded_assistance_and_coverage(self) -> None:
        """Require evidence for both classifications and retain unknowns in the denominator."""
        assisted = {r["id"] for r in self.stories if self.data["assistance_label"] in r["labels"]}
        unassisted = {
            r["id"]
            for r in self.stories
            if r["classification"] == self.data["explicit_unassisted_field"]
        }
        unknown = {r["id"] for r in self.stories} - assisted - unassisted
        self.assertEqual(
            (assisted, unassisted, unknown), ({"101", "102"}, {"103"}, {"104", "105"})
        )
        classified = assisted | unassisted
        self.assertEqual(Fraction(len(classified), len(self.stories)), Fraction(3, 5))
        self.assertEqual(Fraction(len(assisted), len(self.stories)), Fraction(2, 5))
        self.assertEqual(Fraction(len(assisted), len(classified)), Fraction(2, 3))

    def test_partial_mapping_names_affected_scope(self) -> None:
        """A missing team mapping leaves scope evidence incomplete for a historical comparison."""
        case = self.data["partial_mapping_case"]
        missing = set(self.data["member_teams_at_snapshot"]) - set(
            case["teams_with_current_mapping"]
        )
        self.assertEqual(missing, {case["expected_missing_team"]})
        affected = {r["id"] for r in self.stories if missing.intersection(r["teams"])}
        self.assertEqual(affected, set(case["expected_missing_issue_ids"]))

    def test_impact_has_separate_evidence(self) -> None:
        """Measure completed work separately from business impact and individual attribution."""
        completed = [r for r in self.stories if r["status"] == "done"]
        self.assertEqual(sorted(r["cycle_days"] for r in completed), [3, 3, 4, 5])
        self.assertEqual(sum(r["reopened"] for r in completed), 1)
        self.assertEqual(
            [r["id"] for r in completed if r["impact"] is None], ["101", "103", "104"]
        )
        observations = [r["impact"] for r in completed if r["impact"]]
        self.assertEqual(len(observations), 1)
        observation = observations[0]
        self.assertEqual(observation["unit"], "minutes")
        self.assertTrue(observation["source"])
        self.assertEqual(observation["baseline"] - observation["later"], 3)


if __name__ == "__main__":
    unittest.main()
