"""Tests for the date-aware Heinlein record, its derivations and sidecar wiring."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import pathlib
import unittest

from lcats.analysis.science_fiction import evidence
from lcats.analysis.science_fiction import heinlein_temporal
from lcats.analysis.science_fiction import models
from lcats.analysis.science_fiction import pipeline
from lcats.analysis.science_fiction import sidecar

ANALYSIS_DATE = "2026-10-31"


def _period(standing, start=None, end=None, basis="model_asserted"):
    return heinlein_temporal.StandingPeriod(
        standing=standing, basis=basis, from_date=start, to_date=end
    )


def _premise(
    premise_id="p1",
    *,
    timeline=None,
    materiality="central",
    novel="false",
    kind="ordinary",
    prediction=None,
):
    return heinlein_temporal.Premise(
        premise_id=premise_id,
        kind=kind,
        claim=f"Claim {premise_id}.",
        anchor=heinlein_temporal.PremiseAnchor(offset=10, quote=f"Quote {premise_id}."),
        materiality=materiality,
        novel_at_composition=novel,
        timeline=(_period("supported"),) if timeline is None else timeline,
        dated_prediction=prediction,
    )


def _interval(earliest=None, latest=None):
    return heinlein_temporal.CompositionInterval(earliest=earliest, latest=latest)


# A Case of Sunburn: the blue-mist Mars was open until Mariner 4 (15 July 1965).
def _mars_timeline():
    return (_period("open", None, "1965-06"), _period("contradicted", "1965-07", None))


def _analysis(
    *,
    premises=None,
    composition=None,
    essential=None,
    causal=None,
    human=None,
    cutoff=None,
    existing=None,
    status="complete",
    failures=(),
    analysis_id="temporal-1",
):
    premises = (_premise(),) if premises is None else premises
    ids = tuple(premise.premise_id for premise in premises)
    return heinlein_temporal.HeinleinTemporalAnalysis(
        analysis_id=analysis_id,
        story_hash="story-hash",
        evidence_set_id="evidence-set-1",
        provenance=models.ProvenanceRecord(
            run_id="run-temporal",
            rubric_version=heinlein_temporal.TEMPORAL_RUBRIC_VERSION,
            generated_at="2026-10-31T00:00:00Z",
        ),
        analysis_date=ANALYSIS_DATE,
        premises=premises,
        composition=composition or _interval("1957-04", "1957-04"),
        essential=essential
        or heinlein_temporal.CriterionAssessment("present", ids[:1], "Essential."),
        causal=causal
        or heinlein_temporal.CriterionAssessment("present", ids[:1], "Causal."),
        human=human or heinlein_temporal.BorrowedHuman("present", "heinlein-1"),
        model_knowledge_cutoff=cutoff,
        existing_statuses=existing or {},
        status=status,
        failures=failures,
    )


class DateTest(unittest.TestCase):
    def test_bare_year_covers_twelve_months_and_a_month_covers_one(self):
        year = heinlein_temporal.month_range("1965")
        month = heinlein_temporal.month_range("1965-07")

        self.assertEqual(11, year[1] - year[0])
        self.assertEqual(month[0], month[1])
        self.assertTrue(year[0] <= month[0] <= year[1])
        self.assertEqual(month, heinlein_temporal.month_range("1965-07-15"))

    def test_touching_boundary_months_overlap(self):
        touching = (
            _period("open", None, "1965-07"),
            _period("contradicted", "1965-07", None),
        )
        premise = _premise(timeline=touching)

        status = heinlein_temporal.status_as_written(
            premise, _interval("1965-07", "1965-07"), ANALYSIS_DATE
        )

        self.assertEqual("ambiguous", status)

    def test_rejects_malformed_dates(self):
        for text in (
            "65",
            "1965-13",
            "July 1965",
            "",
            None,
            "2020\n",
            "2020-01-99",
            "2021-02-29",
            "２０２０",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                heinlein_temporal.month_range(text)


class TimelineTest(unittest.TestCase):
    def test_must_cover_all_time_without_a_gap(self):
        with self.assertRaises(ValueError):
            _premise(timeline=(_period("open", "1900", None),))
        with self.assertRaises(ValueError):
            _premise(timeline=(_period("open", None, "1900"),))
        with self.assertRaises(ValueError):
            _premise(
                timeline=(
                    _period("open", None, "1900"),
                    _period("supported", "1902", None),
                )
            )
        heinlein_temporal.validate_timeline(())  # unknown timeline is allowed

    def test_adjacent_day_precision_periods_in_one_month_are_accepted(self):
        premise = _premise(
            timeline=(
                _period("open", None, "1965-07-14"),
                _period("contradicted", "1965-07-15", None),
            )
        )

        self.assertEqual(2, len(premise.timeline))
        with self.assertRaises(ValueError):
            _premise(
                timeline=(
                    _period("open", None, "1965-07-15"),
                    _period("contradicted", "1965-07-14", None),
                )
            )

    def test_overlapping_interiors_are_rejected(self):
        with self.assertRaises(ValueError):
            _premise(
                timeline=(
                    _period("open", None, "1970"),
                    _period("contradicted", "1960", None),
                )
            )
        with self.assertRaises(ValueError):
            _premise(
                timeline=(
                    _period("open", None, "1970-06"),
                    _period("contradicted", "1970-05", None),
                )
            )

    def test_touching_and_adjacent_periods_are_accepted(self):
        _premise(
            timeline=(_period("open", None, "1965-07"), _period("supported", "1965-07"))
        )
        _premise(
            timeline=(_period("open", None, "1965-06"), _period("supported", "1965-07"))
        )

    def test_only_the_ends_of_the_timeline_may_be_open(self):
        with self.assertRaises(ValueError):
            _premise(timeline=(_period("open"), _period("contradicted", "1900", None)))

    def test_period_cannot_end_before_it_starts(self):
        with self.assertRaises(ValueError):
            _period("open", "1970", "1960")


class StatusOverIntervalTest(unittest.TestCase):
    def test_r2_present_absent_and_ambiguous(self):
        combine = heinlein_temporal.status_from_standings
        self.assertEqual("present", combine(("supported", "open")))
        self.assertEqual("absent", combine(("contradicted",)))
        self.assertEqual("ambiguous", combine(("open", "contradicted")))
        self.assertEqual("not_assessable", combine(()))

    def test_contested_standing_gives_ambiguous(self):
        timeline = (_period("open", None, "2014"), _period("contested", "2015", None))
        premise = _premise(timeline=timeline, novel="true")

        status = heinlein_temporal.status_as_written(
            premise, _interval("2015", "2015"), ANALYSIS_DATE
        )

        self.assertEqual("ambiguous", status)

    def test_sunburn_flips_at_mariner_4(self):
        premise = _premise(timeline=_mars_timeline(), novel="true")
        status = heinlein_temporal.status_as_written

        self.assertEqual(
            "present", status(premise, _interval("1957-04", "1957-04"), ANALYSIS_DATE)
        )
        self.assertEqual(
            "absent", status(premise, _interval("1970", "1970"), ANALYSIS_DATE)
        )
        # Mariner 4 flew on 15 July 1965, so July itself already has the new standing.
        self.assertEqual(
            "absent", status(premise, _interval("1965-07", "1965-07"), ANALYSIS_DATE)
        )
        self.assertEqual(
            "present", status(premise, _interval("1965-06", "1965-06"), ANALYSIS_DATE)
        )
        self.assertEqual(
            "ambiguous", status(premise, _interval("1957", "1970"), ANALYSIS_DATE)
        )

    def test_missing_interval_is_the_widest_interval(self):
        # A stable premise stays decisive; a time-sensitive one is ambiguous.
        stable = _premise(timeline=(_period("supported"),))
        sensitive = _premise(timeline=_mars_timeline())

        for premise, expected in ((stable, "present"), (sensitive, "ambiguous")):
            self.assertEqual(
                expected,
                heinlein_temporal.status_as_written(
                    premise, _interval(), ANALYSIS_DATE
                ),
            )

    def test_unbounded_latest_ends_at_the_analysis_date(self):
        premise = _premise(timeline=_mars_timeline())

        status = heinlein_temporal.status_as_written(
            premise, _interval("1970", None), ANALYSIS_DATE
        )

        self.assertEqual("absent", status)

    def test_today_is_a_point_interval(self):
        premise = _premise(timeline=_mars_timeline())

        self.assertEqual(
            "absent", heinlein_temporal.status_today(premise, ANALYSIS_DATE, None)
        )
        self.assertEqual(
            "present", heinlein_temporal.status_today(premise, "1960-01-01", None)
        )

    def test_unsettled_claim_beyond_the_cutoff_is_not_assessable(self):
        unsettled = _premise(timeline=(_period("open"),))
        settled = _premise(timeline=(_period("supported"),))
        today = heinlein_temporal.status_today

        self.assertEqual("not_assessable", today(unsettled, ANALYSIS_DATE, "2025-06"))
        self.assertEqual("present", today(unsettled, ANALYSIS_DATE, "2026-12"))
        self.assertEqual("present", today(settled, ANALYSIS_DATE, "2025-06"))


class RelationTest(unittest.TestCase):
    def _relation(self, written, today):
        # Two periods: standing at 1950 and standing now.
        premise = _premise(
            timeline=(_period(written, None, "1999"), _period(today, "2000", None))
        )
        return heinlein_temporal.relation_to_today(
            premise, _interval("1950", "1950"), ANALYSIS_DATE, None
        )

    def test_r3_pairs(self):
        expected = {
            ("supported", "supported"): "stable",
            ("contradicted", "contradicted"): "stable",
            ("open", "open"): "still_open",
            ("open", "supported"): "realized",
            ("contradicted", "supported"): "realized",
            ("supported", "contradicted"): "falsified",
            ("open", "contradicted"): "falsified",
            ("supported", "open"): "not_assessable",
            ("contradicted", "open"): "not_assessable",
            ("contested", "supported"): "not_assessable",
            ("supported", "contested"): "not_assessable",
        }
        for (written, today), relation in expected.items():
            with self.subTest(written=written, today=today):
                self.assertEqual(relation, self._relation(written, today))

    def test_straddling_interval_has_no_relation(self):
        premise = _premise(timeline=_mars_timeline())

        relation = heinlein_temporal.relation_to_today(
            premise, _interval("1957", "1970"), ANALYSIS_DATE, None
        )

        self.assertEqual("not_assessable", relation)

    def test_sunburn_is_falsified_when_composed_before_mariner_4(self):
        premise = _premise(timeline=_mars_timeline())

        relation = heinlein_temporal.relation_to_today(
            premise, _interval("1957-04", "1957-04"), ANALYSIS_DATE, None
        )

        self.assertEqual("falsified", relation)


class CalendarExpiredTest(unittest.TestCase):
    def _expired(self, date):
        premise = _premise(
            prediction=heinlein_temporal.DatedPrediction(date=date, claim="Claim.")
        )
        return heinlein_temporal.calendar_expired(premise, ANALYSIS_DATE)

    def test_past_prediction_is_expired_and_future_is_not(self):
        self.assertTrue(self._expired("2000"))
        self.assertTrue(self._expired("2026-09"))
        self.assertFalse(self._expired("2026"))
        self.assertFalse(self._expired("2026-10"))
        self.assertFalse(self._expired("2030"))

    def test_no_prediction_is_never_expired(self):
        self.assertFalse(heinlein_temporal.calendar_expired(_premise(), ANALYSIS_DATE))


class DifferentTest(unittest.TestCase):
    def test_setting_time_alone_is_never_a_difference(self):
        # Historical fiction faithful to the author's own history: not novel.
        historical = _premise(novel="false")

        self.assertEqual(
            "absent", heinlein_temporal.different_as_written((historical,))
        )

    def test_no_counted_premises_is_absent(self):
        incidental = _premise(materiality="incidental", novel="true")

        self.assertEqual("absent", heinlein_temporal.different_as_written(()))
        self.assertEqual(
            "absent", heinlein_temporal.different_as_written((incidental,))
        )

    def test_any_novel_counted_premise_is_present(self):
        self.assertEqual(
            "present",
            heinlein_temporal.different_as_written(
                (_premise("a", novel="false"), _premise("b", novel="true"))
            ),
        )

    def test_unknown_without_a_novel_premise_is_ambiguous(self):
        self.assertEqual(
            "ambiguous",
            heinlein_temporal.different_as_written(
                (_premise("a", novel="false"), _premise("b", novel="unknown"))
            ),
        )

    def test_counterfactual_divergence_is_novel_by_definition(self):
        with self.assertRaises(ValueError):
            _premise(kind="counterfactual_divergence", novel="false")
        divergence = _premise(kind="counterfactual_divergence", novel="true")

        self.assertEqual(
            "present", heinlein_temporal.different_as_written((divergence,))
        )

    def test_alternate_history_divergence_is_not_falsified_by_the_record(self):
        # The timeline describes the enabling mechanism, so a divergence that
        # history did not take is not a false fact.
        mechanism = (_period("open"),)
        divergence = _premise(
            kind="counterfactual_divergence", novel="true", timeline=mechanism
        )

        status = heinlein_temporal.status_as_written(
            divergence, _interval("2015", "2015"), ANALYSIS_DATE
        )

        self.assertEqual("present", status)


class SpeculativeAndProfileTest(unittest.TestCase):
    def test_flag_counts_novel_and_unsupported_counted_premises(self):
        premises = (
            _premise("a", novel="true", materiality="central"),
            _premise("b", timeline=_mars_timeline(), materiality="substantial"),
            _premise("c", novel="true", materiality="incidental"),
            _premise("d", materiality="central"),
        )

        flag = heinlein_temporal.speculative_flag(
            premises, _interval("1957", "1957"), ANALYSIS_DATE
        )

        self.assertEqual(
            {
                "has": True,
                "counted": 2,
                "by_materiality": {"central": 1, "substantial": 1},
            },
            flag,
        )

    def test_realist_story_has_no_speculative_premises(self):
        flag = heinlein_temporal.speculative_flag(
            (_premise("a"),), _interval("1908", "1908"), ANALYSIS_DATE
        )

        self.assertFalse(flag["has"])

    def test_profile_table_rows(self):
        category = heinlein_temporal.profile_category
        rows = [
            ("present", "present", "evergreen"),
            ("present", "absent", "overtaken"),
            ("present", "ambiguous", "plausible_when_written_today_undetermined"),
            ("present", "not_assessable", "plausible_when_written_today_undetermined"),
            ("absent", "present", "plausible_only_in_retrospect"),
            ("absent", "absent", "fails_when_written"),
            ("absent", "ambiguous", "fails_when_written"),
            ("absent", "not_assessable", "fails_when_written"),
            ("ambiguous", "present", "undetermined"),
            ("ambiguous", "absent", "undetermined"),
            ("not_assessable", "present", "undetermined"),
        ]
        for written, today, expected in rows:
            with self.subTest(written=written, today=today):
                self.assertEqual(expected, category(written, today, True))
                self.assertEqual("not_applicable", category(written, today, False))
        self.assertTrue(
            {row[2] for row in rows} | {"not_applicable"}
            == heinlein_temporal.PROFILE_CATEGORIES
        )


class UnknownTimelineTest(unittest.TestCase):
    """R2: ``not_assessable`` is used when the model cannot state the timeline."""

    def test_an_empty_timeline_is_a_valid_unknown(self):
        premise = _premise(timeline=())

        self.assertFalse(premise.timeline_known)
        self.assertTrue(_premise().timeline_known)

    def test_statuses_and_relation_are_not_assessable(self):
        premise = _premise(timeline=())
        interval = _interval("1957", "1957")

        self.assertEqual(
            "not_assessable",
            heinlein_temporal.status_as_written(premise, interval, ANALYSIS_DATE),
        )
        self.assertEqual(
            "not_assessable",
            heinlein_temporal.status_today(premise, ANALYSIS_DATE, "2025-01"),
        )
        self.assertEqual(
            "not_assessable",
            heinlein_temporal.relation_to_today(
                premise, interval, ANALYSIS_DATE, "2025-01"
            ),
        )

    def test_an_unknown_premise_is_speculative_and_explains_itself(self):
        premise = _premise("mystery", timeline=())
        interval = _interval("1957", "1957")

        self.assertTrue(
            heinlein_temporal.is_speculative(premise, interval, ANALYSIS_DATE)
        )
        self.assertEqual(
            "mystery: standing timeline could not be determined",
            heinlein_temporal.premise_condition(premise, interval, ANALYSIS_DATE),
        )

    def test_an_unknown_premise_prevents_a_vacuous_present(self):
        analysis = _analysis(premises=(_premise(timeline=()),))
        assessment = analysis.assessment()

        self.assertEqual("ambiguous", assessment["plausible_as_written"])
        self.assertEqual("ambiguous", assessment["plausible_today"])
        self.assertEqual("undetermined", assessment["category"])
        self.assertIn("could not be determined", assessment["condition"])

    def test_an_uncounted_unknown_premise_does_not_explain_the_record(self):
        analysis = _analysis(
            premises=(
                _premise("main"),
                _premise("minor", timeline=(), materiality="incidental"),
            )
        )
        assessment = analysis.assessment()

        self.assertIsNone(assessment["condition"])
        by_id = {item["premise_id"]: item for item in assessment["per_premise"]}
        self.assertIn("could not be determined", by_id["minor"]["condition"])

    def test_an_unknown_premise_round_trips_and_validates(self):
        analysis = _analysis(premises=(_premise(timeline=()),))
        data = analysis.to_dict()

        self.assertEqual([], data["premises"][0]["timeline"])
        rebuilt = heinlein_temporal.analysis_from_dict(data)
        self.assertEqual(analysis.assessment(), rebuilt.assessment())


class CompositionWindowTest(unittest.TestCase):
    def test_a_composition_after_the_analysis_date_is_rejected(self):
        for composition in (
            _interval("2040", None),
            _interval(None, "2040"),
            _interval("2026-12", "2027"),
            _interval("2026-11", "2026-12"),
        ):
            with self.subTest(earliest=composition.earliest, latest=composition.latest):
                with self.assertRaises(ValueError):
                    heinlein_temporal.validate_composition_window(
                        composition, ANALYSIS_DATE
                    )
                with self.assertRaises(ValueError):
                    _analysis(composition=composition)

    def test_the_analysis_month_and_earlier_are_accepted(self):
        for composition in (
            _interval(None, None),
            _interval("1957", "1957"),
            _interval("2026-10", "2026-10"),
            _interval("2026-10", None),
        ):
            with self.subTest(earliest=composition.earliest, latest=composition.latest):
                heinlein_temporal.validate_composition_window(
                    composition, ANALYSIS_DATE
                )
                _analysis(composition=composition)

    def test_the_sidecar_validator_rejects_a_stored_late_composition(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        broken = copy.deepcopy(data)
        broken["analyses"]["heinlein_temporal"][0]["composition"].update(
            earliest="2040", latest=None
        )

        self.assertIn(
            "invalid_heinlein_temporal",
            {f.kind for f in sidecar.validate_sidecar(broken).findings},
        )


class VerdictTest(unittest.TestCase):
    def _statuses(self, **overrides):
        statuses = {name: "present" for name in models.HEINLEIN_CRITERION_IDS}
        statuses.update(overrides)
        return statuses

    def test_conjunction_over_five_statuses(self):
        verdict = heinlein_temporal.verdict_as_written
        self.assertEqual(("qualifies", "consistent", []), verdict(self._statuses()))
        self.assertEqual(
            "does_not_qualify", verdict(self._statuses(plausible="absent"))[0]
        )
        self.assertEqual("indeterminate", verdict(self._statuses(human="ambiguous"))[0])

    def test_not_computed_human_is_indeterminate_not_a_failure(self):
        verdict, consistency, _ = heinlein_temporal.verdict_as_written(
            self._statuses(human=heinlein_temporal.NOT_COMPUTED)
        )

        self.assertEqual(("indeterminate", "consistent"), (verdict, consistency))

    def test_prerequisite_violation_is_reported_not_forced(self):
        verdict, consistency, violations = heinlein_temporal.verdict_as_written(
            self._statuses(different="absent")
        )

        self.assertEqual(("indeterminate", "inconsistent"), (verdict, consistency))
        self.assertIn(["essential", "different"], violations)


class AnalysisTest(unittest.TestCase):
    def test_no_speculative_premises_is_present_and_not_applicable(self):
        # A realist story: the model reports essential and causal as absent.
        analysis = _analysis(
            premises=(_premise("a", materiality="central"),),
            composition=_interval("1908", "1908"),
            essential=heinlein_temporal.CriterionAssessment("absent"),
            causal=heinlein_temporal.CriterionAssessment("absent"),
        )

        assessment = analysis.assessment()

        self.assertEqual("present", assessment["plausible_as_written"])
        self.assertEqual("present", assessment["plausible_today"])
        self.assertFalse(assessment["speculative_premises"]["has"])
        self.assertEqual("not_applicable", assessment["category"])
        self.assertEqual("absent", assessment["different_as_written"])
        self.assertEqual("does_not_qualify", assessment["verdict_as_written"])

    def test_no_counted_premises_is_present_vacuously(self):
        analysis = _analysis(
            premises=(_premise("a", materiality="incidental"),),
            essential=heinlein_temporal.CriterionAssessment("absent"),
            causal=heinlein_temporal.CriterionAssessment("absent"),
        )

        assessment = analysis.assessment()

        self.assertEqual("present", assessment["plausible_as_written"])
        self.assertEqual("present", assessment["plausible_today"])
        self.assertIsNone(assessment["today_reason"])

    def test_sunburn_is_overtaken_with_a_stated_condition_when_date_unknown(self):
        premise = _premise("mars", timeline=_mars_timeline(), novel="true")
        known = _analysis(
            premises=(premise,), composition=_interval("1957-04", "1957-04")
        )
        unknown = _analysis(premises=(premise,), composition=_interval())

        self.assertEqual("overtaken", known.assessment()["category"])
        self.assertEqual("ambiguous", unknown.assessment()["plausible_as_written"])
        self.assertEqual("undetermined", unknown.assessment()["category"])
        self.assertIn("mars", unknown.assessment()["condition"])
        self.assertIsNone(known.assessment()["condition"])

    def test_expired_prediction_is_excluded_from_today_and_never_evergreen(self):
        expired = _premise(
            "future-history",
            timeline=(
                _period("open", None, "1961"),
                _period("contradicted", "1962", None),
            ),
            novel="true",
            prediction=heinlein_temporal.DatedPrediction("2000", "20 billion by 2000."),
        )
        analysis = _analysis(premises=(expired,), composition=_interval("1962", "1962"))

        assessment = analysis.assessment()

        self.assertTrue(assessment["per_premise"][0]["calendar_expired"])
        self.assertEqual("not_assessable", assessment["plausible_today"])
        self.assertEqual(
            heinlein_temporal.TODAY_REASON_ALL_EXPIRED, assessment["today_reason"]
        )
        self.assertTrue(assessment["speculative_premises"]["has"])
        self.assertNotEqual("evergreen", assessment["category"])

    def test_one_expired_premise_does_not_hide_the_others(self):
        expired = _premise(
            "dated",
            timeline=(_period("contradicted"),),
            prediction=heinlein_temporal.DatedPrediction("2000", "By 2000."),
        )
        live = _premise("live", novel="true", timeline=(_period("open"),))
        analysis = _analysis(
            premises=(expired, live), composition=_interval("1962", "1962")
        )

        assessment = analysis.assessment()

        self.assertEqual("absent", assessment["plausible_as_written"])
        self.assertEqual("present", assessment["plausible_today"])
        self.assertIsNone(assessment["today_reason"])

    def test_willstone_style_divergence_with_contested_theory(self):
        divergence = _premise(
            "antibiotics",
            kind="counterfactual_divergence",
            novel="true",
            timeline=(_period("open"),),
        )
        multiverse = _premise(
            "multiverse",
            novel="true",
            timeline=(
                _period("open", None, "2014"),
                _period("contested", "2015", None),
            ),
        )
        analysis = _analysis(
            premises=(divergence, multiverse), composition=_interval("2015", "2015")
        )

        assessment = analysis.assessment()

        self.assertEqual("present", assessment["different_as_written"])
        self.assertEqual("ambiguous", assessment["plausible_as_written"])
        self.assertEqual("undetermined", assessment["category"])

    def test_comparison_reports_only_differences_for_information(self):
        analysis = _analysis(existing={"different": "present", "plausible": "absent"})

        differences = analysis.assessment()["comparison_with_existing"]

        self.assertEqual(
            [
                {
                    "criterion_id": "plausible",
                    "temporal": "present",
                    "existing": "absent",
                },
            ],
            [d for d in differences if d["criterion_id"] == "plausible"],
        )
        self.assertNotIn("human", {d["criterion_id"] for d in differences})

    def test_criteria_must_cite_known_premises(self):
        with self.assertRaises(ValueError):
            _analysis(
                essential=heinlein_temporal.CriterionAssessment(
                    "present", ("nope",), "x"
                )
            )
        with self.assertRaises(ValueError):
            heinlein_temporal.CriterionAssessment("present", (), "x")

    def test_human_needs_a_source_unless_not_computed(self):
        with self.assertRaises(ValueError):
            heinlein_temporal.BorrowedHuman("present", None)
        heinlein_temporal.BorrowedHuman()

    def test_requires_its_own_provenance_version(self):
        with self.assertRaises(ValueError):
            dataclasses.replace(
                _analysis(),
                provenance=models.ProvenanceRecord(
                    run_id="r", rubric_version=models.HEINLEIN_RUBRIC_VERSION
                ),
            )

    def test_round_trips_through_serialized_form(self):
        analysis = _analysis(
            premises=(
                _premise(
                    "p1",
                    timeline=_mars_timeline(),
                    novel="true",
                    prediction=heinlein_temporal.DatedPrediction("1985", "Colony."),
                ),
            ),
            cutoff="2025-06",
            existing={"human": "present"},
        )
        data = analysis.to_dict()

        rebuilt = heinlein_temporal.analysis_from_dict(copy.deepcopy(data))

        self.assertEqual(data, rebuilt.to_dict())

    def test_parsing_rejects_unknown_keys_and_bad_shapes(self):
        data = _analysis().to_dict()
        for mutate in (
            lambda d: d["premises"][0].update(extra=1),
            lambda d: d["premises"][0]["timeline"][0].update(standing="maybe"),
            lambda d: d.update(premises="nope"),
            lambda d: d["composition"].update(earliest="x"),
        ):
            broken = copy.deepcopy(data)
            mutate(broken)
            with self.subTest(), self.assertRaises(ValueError):
                heinlein_temporal.analysis_from_dict(broken)


def _evidence_set() -> evidence.EvidenceSet:
    return evidence.EvidenceSet(
        evidence_set_id="evidence-set-1",
        story_hash="story-hash",
        records=(),
        quarantined=(),
        conflicts=(),
    )


def _inputs(*, with_temporal: bool, analysis=None) -> pipeline.SidecarAssemblyInputs:
    temporal = ()
    if with_temporal:
        temporal = (analysis or _analysis(),)
    return pipeline.SidecarAssemblyInputs(
        lcats_id="bucket/story",
        story_path="bucket/story/story.json",
        story_hash="story-hash",
        evidence_sets=(_evidence_set(),),
        heinlein_temporal_analyses=temporal,
    )


class CriterionRationaleTest(unittest.TestCase):
    def test_rationale_must_be_a_string(self):
        for bad in (None, {"a": 1}, 3, ["x"]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    heinlein_temporal.CriterionAssessment("absent", (), bad)
        heinlein_temporal.CriterionAssessment("absent", (), "")

    def test_a_loaded_null_rationale_is_rejected(self):
        for key in ("essential_as_written", "causal_as_written"):
            data = _analysis().to_dict()
            data["assessment"][key]["rationale"] = None
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    heinlein_temporal.analysis_from_dict(data)


class SidecarWiringTest(unittest.TestCase):
    def _kinds(self, data) -> set[str]:
        return {finding.kind for finding in sidecar.validate_sidecar(data).findings}

    def test_new_fields_are_appended_last(self):
        for cls, previous_last in (
            (models.ScienceFictionSidecarEnvelope, "heinlein_analyses"),
            (pipeline.SidecarAssemblyInputs, "heinlein_analyses"),
            (models.CurrentPointers, "heinlein_analysis_id"),
        ):
            with self.subTest(cls=cls.__name__):
                names = [field.name for field in dataclasses.fields(cls)]
                self.assertEqual(names[-1].startswith("heinlein_temporal"), True, names)
                self.assertEqual(previous_last, names[-2])

    def test_sidecar_round_trips_with_current_pointer(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))

        self.assertEqual("temporal-1", data["current"]["heinlein_temporal_analysis_id"])
        self.assertEqual(
            "heinlein-temporal-v2",
            data["analyses"]["heinlein_temporal"][0]["provenance"]["rubric_version"],
        )
        self.assertTrue(sidecar.validate_sidecar(data).valid)
        self.assertEqual(data, json.loads(sidecar.dumps_json(data)))

    def test_omitted_when_empty_and_existing_fingerprint_is_unchanged(self):
        inputs = _inputs(with_temporal=False)
        data = pipeline.assemble_sidecar_data(inputs)
        fingerprint = pipeline.effective_fingerprint(inputs)

        self.assertNotIn("heinlein_temporal", data["analyses"])
        self.assertNotIn("heinlein_temporal_analysis_id", data["current"])
        self.assertNotIn("heinlein_temporal_analyses", fingerprint["inputs"])
        self.assertEqual(models.SCIENCE_FICTION_SIDECAR_VERSION, data["schema_version"])
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_existing_hashes_match_the_values_computed_before_this_change(self):
        # Computed on origin/main before the heinlein_temporal kind existed, for
        # a story with an evidence set and no analyses. A change to either hash
        # would invalidate every existing sidecar and assembly checkpoint.
        inputs = _inputs(with_temporal=False)

        self.assertEqual(
            "53ace98844350fe1082264c4a6749a1a50fdd8623c77abe9df64efe1dcd52407",
            pipeline.effective_fingerprint(inputs)["sha256"],
        )
        self.assertEqual(
            "048275dda559f4321f16976c78be4a191f79c024649b499a5b1211bb61837331",
            hashlib.sha256(
                json.dumps(
                    pipeline.assemble_sidecar_data(inputs), sort_keys=True
                ).encode()
            ).hexdigest(),
        )

    def test_schema_version_is_not_bumped(self):
        self.assertEqual(
            "science-fiction-sidecar-v1", models.SCIENCE_FICTION_SIDECAR_VERSION
        )

    def test_adding_the_record_changes_the_fingerprint(self):
        without = pipeline.effective_fingerprint(_inputs(with_temporal=False))
        with_it = pipeline.effective_fingerprint(_inputs(with_temporal=True))

        self.assertNotEqual(without["sha256"], with_it["sha256"])

    def test_validator_rejects_a_hand_edited_assessment(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        broken = copy.deepcopy(data)
        broken["analyses"]["heinlein_temporal"][0]["assessment"][
            "category"
        ] = "evergreen"

        self.assertIn("heinlein_temporal_assessment_mismatch", self._kinds(broken))

    def test_validator_rejects_edits_outside_the_assessment(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        edits = (
            lambda a: a["premises"][0]["timeline"][0].update(source=5),
            lambda a: a["premises"][0]["anchor"].update(extra=1),
            lambda a: a["composition"].update(caveats=[1, 2]),
        )
        for edit in edits:
            broken = copy.deepcopy(data)
            edit(broken["analyses"]["heinlein_temporal"][0])
            with self.subTest(edit=edit):
                self.assertTrue(
                    {
                        "invalid_heinlein_temporal",
                        "heinlein_temporal_record_mismatch",
                    }
                    & self._kinds(broken)
                )

    def test_validator_distinguishes_json_types_in_derived_values(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        edits = (
            lambda a: a["per_premise"][0].update(calendar_expired=0),
            lambda a: a["speculative_premises"].update(has=0),
            lambda a: a["speculative_premises"].update(counted=False),
        )
        for edit in edits:
            broken = copy.deepcopy(data)
            edit(broken["analyses"]["heinlein_temporal"][0]["assessment"])
            with self.subTest(edit=edit):
                self.assertIn(
                    "heinlein_temporal_assessment_mismatch", self._kinds(broken)
                )

    def test_validator_rejects_invalid_inputs_wrong_rubric_and_dangling_pointer(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        broken = copy.deepcopy(data)
        analysis = broken["analyses"]["heinlein_temporal"][0]
        analysis["premises"][0]["timeline"][0]["standing"] = "maybe"
        analysis["provenance"]["rubric_version"] = models.HEINLEIN_RUBRIC_VERSION
        broken["current"]["heinlein_temporal_analysis_id"] = "missing"

        self.assertTrue(
            {"invalid_heinlein_temporal", "invalid_rubric_version", "missing_reference"}
            <= self._kinds(broken)
        )

    def test_failed_record_never_becomes_current(self):
        failed = _analysis(
            status="failed",
            failures=(
                models.FailureRecord(
                    stage="heinlein_temporal", kind="Timeout", message="timed out"
                ),
            ),
        )

        data = pipeline.assemble_sidecar_data(
            _inputs(with_temporal=True, analysis=failed)
        )

        self.assertNotIn("heinlein_temporal_analysis_id", data["current"])

    def test_stage_is_accepted_as_partial_success(self):
        record = models.PartialSuccessRecord(
            completed_stages=("evidence",),
            failed_stages=(
                models.FailureRecord(
                    stage="heinlein_temporal", kind="Timeout", message="timed out"
                ),
            ),
        )
        inputs = dataclasses.replace(
            _inputs(with_temporal=False), partial_success=record
        )

        data = pipeline.assemble_sidecar_data(inputs)

        self.assertTrue(sidecar.validate_sidecar(data).valid)


if __name__ == "__main__":
    unittest.main()


class _Paragraph:
    def __init__(self, paragraph_id, start_char, text):
        self.paragraph_id = paragraph_id
        self.start_char = start_char
        self.text = text


PARAGRAPHS = (
    _Paragraph("p1", 0, "Mars was a world of blue mist."),
    _Paragraph("p2", 32, "The ship left in 1985 for the red planet."),
)


def _tool_premise(**overrides):
    premise = {
        "premise_id": "mars",
        "kind": "ordinary",
        "claim": "Mars is habitable.",
        "paragraph_id": "p1",
        "quote": "blue mist",
        "materiality": "central",
        "novel_at_composition": "true",
        "dated_prediction": None,
        "timeline": [
            {
                "from": None,
                "to": "1965",
                "standing": "open",
                "evidence_kind": "real_world",
                "source": "Pre-Mariner.",
            },
            {
                "from": "1965",
                "to": None,
                "standing": "contradicted",
                "evidence_kind": "real_world",
                "source": "Mariner 4 flyby, July 1965.",
            },
        ],
    }
    premise.update(overrides)
    return premise


def _tool_result(**overrides):
    result = {
        "premises": [_tool_premise()],
        "essential": {"status": "present", "premise_ids": ["mars"], "rationale": "E."},
        "causal": {"status": "absent", "premise_ids": [], "rationale": "C."},
    }
    result.update(overrides)
    return result


def _build(tool_result, **overrides):
    arguments = dict(
        analysis_id="temporal-1",
        story_hash="story-hash",
        evidence_set_id="evidence-set-1",
        provenance=models.ProvenanceRecord(
            run_id="run-temporal",
            rubric_version=heinlein_temporal.TEMPORAL_RUBRIC_VERSION,
            generated_at="2026-10-31T00:00:00Z",
        ),
        analysis_date=ANALYSIS_DATE,
        model_knowledge_cutoff=None,
        composition=_interval("1957-04", "1957-04"),
        human=heinlein_temporal.BorrowedHuman(),
        existing_statuses={},
        tool_result=tool_result,
        paragraphs=PARAGRAPHS,
    )
    arguments.update(overrides)
    return heinlein_temporal.build_analysis(**arguments)


def _heinlein_source(
    status="complete", story_hash="story-hash", set_id="evidence-set-1"
):
    criteria = tuple(
        models.HeinleinCriterion(
            criterion_id=criterion_id,
            status="not_assessable" if criterion_id == "human" else "present",
            supporting_evidence=(
                () if criterion_id == "human" else (_evidence_reference(),)
            ),
            rationale="r",
        )
        for criterion_id in models.HEINLEIN_CRITERION_IDS
    )
    return models.HeinleinAnalysis(
        analysis_id="heinlein-1",
        story_hash=story_hash,
        evidence_set_id=set_id,
        criteria=criteria,
        provenance=models.ProvenanceRecord(
            run_id="run-heinlein",
            rubric_version=models.HEINLEIN_RUBRIC_VERSION,
            generated_at="2026-10-31T00:00:00Z",
        ),
        status=status,
    )


def _evidence_reference():
    return models.EvidenceReference(
        evidence_set_id="evidence-set-1", evidence_id="ev-1"
    )


def _assert_quarantined(test, tool_result, reason, **build_overrides):
    """The bad premise is set aside by itself and the record is still built."""

    analysis = _build(tool_result, **build_overrides)
    test.assertEqual((), analysis.premises)
    test.assertEqual(1, len(analysis.premise_quarantine))
    test.assertIn(reason, analysis.premise_quarantine[0].reason)
    test.assertEqual("complete", analysis.status)
    return analysis


class BuildAnalysisTest(unittest.TestCase):
    def test_builds_a_record_with_model_asserted_basis_and_a_found_anchor(self):
        analysis = _build(_tool_result())

        premise = analysis.premises[0]
        self.assertEqual(
            "Mars was a world of blue mist.".index("blue mist"), premise.anchor.offset
        )
        self.assertEqual({"model_asserted"}, {p.basis for p in premise.timeline})
        self.assertEqual("present", analysis.essential.status)
        self.assertEqual("absent", analysis.assessment()["plausible_today"])

    def test_anchor_offset_is_paragraph_start_plus_position(self):
        result = _tool_result(
            premises=[_tool_premise(paragraph_id="p2", quote="red planet")]
        )

        premise = _build(result).premises[0]

        self.assertEqual(
            32 + PARAGRAPHS[1].text.index("red planet"), premise.anchor.offset
        )

    def test_quarantines_a_quote_that_is_not_in_the_cited_paragraph(self):
        for bad, reason in (
            (_tool_premise(quote="not in the story"), "not in the cited paragraph"),
            # In p2, not p1: a premise is never moved to another paragraph.
            (_tool_premise(quote="red planet"), "not in the cited paragraph"),
            (_tool_premise(paragraph_id="p9"), "not a paragraph of the story"),
        ):
            with self.subTest(bad=bad["paragraph_id"], quote=bad["quote"]):
                analysis = _assert_quarantined(
                    self, _tool_result(premises=[bad]), reason
                )
                self.assertEqual(bad, analysis.premise_quarantine[0].premise)

    def test_unknown_keys_are_rejected_at_every_level(self):
        period = dict(_tool_premise()["timeline"][0], extra=1)
        response_cases = (
            _tool_result(extra=1),
            _tool_result(
                essential={
                    "status": "absent",
                    "premise_ids": [],
                    "rationale": "",
                    "x": 1,
                }
            ),
        )
        for index, bad in enumerate(response_cases):
            with self.subTest(response=index):
                with self.assertRaises(ValueError):
                    _build(bad)
        # Inside one premise, an unknown key sets that premise aside by itself.
        premise_cases = (
            _tool_premise(extra=1),
            _tool_premise(timeline=[period]),
            _tool_premise(dated_prediction={"date": "1985", "claim": "c", "x": 1}),
        )
        for index, bad in enumerate(premise_cases):
            with self.subTest(premise=index):
                _assert_quarantined(
                    self, _tool_result(premises=[bad]), "unexpected keys"
                )

    def test_a_model_supplied_derived_value_is_rejected_not_discarded(self):
        premise = _tool_premise(status_as_written="present")

        analysis = _assert_quarantined(
            self, _tool_result(premises=[premise]), "unexpected keys"
        )
        self.assertIn("status_as_written", analysis.premise_quarantine[0].reason)

    def test_every_period_must_name_its_source(self):
        period = {
            "from": None,
            "to": None,
            "standing": "supported",
            "evidence_kind": "real_world",
            "source": "",
        }

        _assert_quarantined(
            self,
            _tool_result(premises=[_tool_premise(timeline=[period])]),
            "source must be a non-empty string",
        )

    def test_criteria_must_cite_known_premises_and_be_present_with_support(self):
        with self.assertRaises(ValueError):
            _build(
                _tool_result(
                    essential={
                        "status": "present",
                        "premise_ids": ["nope"],
                        "rationale": "",
                    }
                )
            )
        with self.assertRaises(ValueError):
            _build(
                _tool_result(
                    causal={"status": "present", "premise_ids": [], "rationale": ""}
                )
            )

    def test_an_empty_timeline_is_the_unknown_case(self):
        analysis = _build(_tool_result(premises=[_tool_premise(timeline=[])]))

        self.assertFalse(analysis.premises[0].timeline_known)
        self.assertEqual("ambiguous", analysis.assessment()["plausible_as_written"])

    def test_a_dated_prediction_is_parsed(self):
        result = _tool_result(
            premises=[
                _tool_premise(dated_prediction={"date": "1985", "claim": "Landing."})
            ]
        )

        analysis = _build(result)

        self.assertEqual("1985", analysis.premises[0].dated_prediction.date)
        self.assertTrue(analysis.assessment()["per_premise"][0]["calendar_expired"])

    def test_the_built_record_round_trips_and_validates(self):
        analysis = _build(_tool_result())

        rebuilt = heinlein_temporal.analysis_from_dict(analysis.to_dict())

        self.assertEqual(analysis.assessment(), rebuilt.assessment())


class RequiredKeysTest(unittest.TestCase):
    def test_an_omitted_key_is_rejected_but_an_explicit_null_is_allowed(self):
        period = {
            "standing": "supported",
            "evidence_kind": "real_world",
            "source": "A fact.",
        }
        _assert_quarantined(
            self,
            _tool_result(premises=[_tool_premise(timeline=[period])]),
            "missing keys",
        )
        explicit = dict(period, **{"from": None, "to": None})
        analysis = _build(_tool_result(premises=[_tool_premise(timeline=[explicit])]))
        self.assertEqual(1, len(analysis.premises[0].timeline))

    def test_every_premise_criterion_and_result_key_is_required(self):
        premise = _tool_premise()
        del premise["dated_prediction"]
        _assert_quarantined(self, _tool_result(premises=[premise]), "missing keys")
        for key in ("kind", "claim", "quote", "materiality", "timeline"):
            broken = _tool_premise()
            del broken[key]
            with self.subTest(key=key):
                _assert_quarantined(
                    self, _tool_result(premises=[broken]), "missing keys"
                )
        for key in ("status", "premise_ids", "rationale"):
            criterion = {"status": "absent", "premise_ids": [], "rationale": ""}
            del criterion[key]
            with self.subTest(criterion=key):
                with self.assertRaises(ValueError):
                    _build(_tool_result(causal=criterion))
        for key in ("premises", "essential", "causal"):
            result = _tool_result()
            del result[key]
            with self.subTest(result=key):
                with self.assertRaises(ValueError):
                    _build(result)
        _assert_quarantined(
            self,
            _tool_result(premises=[_tool_premise(dated_prediction={"date": "1985"})]),
            "missing keys",
        )


class BorrowHumanTest(unittest.TestCase):
    def test_copies_human_and_the_source_id_from_a_matching_complete_record(self):
        human, statuses = heinlein_temporal.borrow_human(
            _heinlein_source(),
            story_hash="story-hash",
            evidence_set_id="evidence-set-1",
        )

        self.assertEqual("not_assessable", human.status)
        self.assertEqual("heinlein-1", human.source_heinlein_analysis_id)
        self.assertEqual(set(models.HEINLEIN_CRITERION_IDS), set(statuses))

    def test_missing_failed_or_mismatched_sources_give_not_computed(self):
        failed = dataclasses.replace(_heinlein_source(), status="failed")
        cases = {
            "missing": None,
            "failed": failed,
            "other story": _heinlein_source(story_hash="other"),
            "other evidence": _heinlein_source(set_id="other"),
        }
        for name, source in cases.items():
            with self.subTest(name):
                human, statuses = heinlein_temporal.borrow_human(
                    source, story_hash="story-hash", evidence_set_id="evidence-set-1"
                )
                self.assertEqual("not_computed", human.status)
                self.assertIsNone(human.source_heinlein_analysis_id)
                self.assertEqual({}, statuses)


class FailedAnalysisTest(unittest.TestCase):
    def test_a_failed_record_is_valid_and_never_asserts_a_verdict(self):
        analysis = heinlein_temporal.failed_analysis(
            analysis_id="temporal-1",
            story_hash="story-hash",
            evidence_set_id="evidence-set-1",
            provenance=models.ProvenanceRecord(
                run_id="run-temporal",
                rubric_version=heinlein_temporal.TEMPORAL_RUBRIC_VERSION,
                generated_at="2026-10-31T00:00:00Z",
            ),
            analysis_date=ANALYSIS_DATE,
            model_knowledge_cutoff=None,
            failure=models.FailureRecord(
                stage="heinlein_temporal", kind="ValueError", message="x"
            ),
            composition=_interval("1957", "1958"),
        )

        self.assertEqual("1957", analysis.composition.earliest)
        self.assertEqual("failed", analysis.status)
        self.assertEqual("not_assessable", analysis.essential.status)
        self.assertEqual("indeterminate", analysis.assessment()["verdict_as_written"])


WRAPPED = (
    _Paragraph("p00001", 0, "The ship\n    left in 1985 for the\nred planet."),
    _Paragraph("p00002", 50, "Mars was a world of blue mist."),
)


def _wrapped_result(*premises, essential=None, causal=None):
    return _tool_result(
        premises=list(premises),
        essential=essential
        or {"status": "present", "premise_ids": ["mars"], "rationale": "E."},
        causal=causal or {"status": "absent", "premise_ids": [], "rationale": "C."},
    )


class PremiseAnchoringTest(unittest.TestCase):
    """WI-SF-0137: the three variations the owner accepted, and nothing more."""

    def _anchor(self, **premise):
        analysis = _build(_wrapped_result(_tool_premise(**premise)), paragraphs=WRAPPED)
        self.assertEqual((), analysis.premise_quarantine)
        return analysis.premises[0].anchor

    def test_an_exact_quote_has_no_match_notes_and_serializes_as_before(self):
        anchor = self._anchor(paragraph_id="p00002", quote="blue mist")

        self.assertEqual((), anchor.match_notes)
        self.assertEqual({"offset", "quote"}, set(anchor.to_dict()))

    def test_line_breaks_and_spacing_are_accepted_and_noted(self):
        anchor = self._anchor(
            paragraph_id="p00001", quote="The ship left in 1985 for the red planet."
        )

        self.assertEqual((heinlein_temporal.NOTE_SPACING,), anchor.match_notes)
        self.assertEqual(0, anchor.offset)
        # The stored quote is the paragraph's own text, so it agrees with the offset.
        self.assertEqual(WRAPPED[0].text, anchor.quote)

    def test_one_pair_of_wrapping_quotation_marks_is_removed_and_noted(self):
        for quote in ('"blue mist"', "“blue mist”", "'blue mist'"):
            with self.subTest(quote=quote):
                anchor = self._anchor(paragraph_id="p00002", quote=quote)
                self.assertEqual(
                    (heinlein_temporal.NOTE_WRAPPING_QUOTES,), anchor.match_notes
                )
                self.assertEqual("blue mist", anchor.quote)
                self.assertEqual(50 + WRAPPED[1].text.index("blue"), anchor.offset)

    def test_wrapping_quotation_marks_and_line_breaks_together(self):
        anchor = self._anchor(paragraph_id="p00001", quote='"left in 1985 for the red"')

        self.assertEqual(
            (heinlein_temporal.NOTE_WRAPPING_QUOTES, heinlein_temporal.NOTE_SPACING),
            anchor.match_notes,
        )
        self.assertEqual("left in 1985 for the\nred", anchor.quote)

    def test_a_short_paragraph_id_is_padded_only_when_that_paragraph_exists(self):
        anchor = self._anchor(paragraph_id="p2", quote="blue mist")

        self.assertEqual(("read paragraph_id 'p2' as 'p00002'",), anchor.match_notes)
        analysis = _build(
            _wrapped_result(_tool_premise(paragraph_id="p009", quote="blue mist")),
            paragraphs=WRAPPED,
        )
        self.assertEqual((), analysis.premises)
        self.assertEqual(
            heinlein_temporal.REASON_UNKNOWN_PARAGRAPH,
            analysis.premise_quarantine[0].reason,
        )

    def test_case_quotation_style_and_dashes_are_not_relaxed(self):
        for quote in ("BLUE MIST", "“blue” mist", "blue—mist"):
            with self.subTest(quote=quote):
                analysis = _build(
                    _wrapped_result(_tool_premise(paragraph_id="p00002", quote=quote)),
                    paragraphs=WRAPPED,
                )
                self.assertEqual((), analysis.premises)
                self.assertEqual(
                    heinlein_temporal.REASON_NOT_IN_PARAGRAPH,
                    analysis.premise_quarantine[0].reason,
                )

    def test_an_ellipsis_is_never_accepted_and_has_its_own_reason(self):
        for quote in ("Mars was ... blue mist.", "Mars was…blue mist."):
            with self.subTest(quote=quote):
                analysis = _build(
                    _wrapped_result(_tool_premise(paragraph_id="p00002", quote=quote)),
                    paragraphs=WRAPPED,
                )
                self.assertEqual(
                    heinlein_temporal.REASON_ELLIPSIS,
                    analysis.premise_quarantine[0].reason,
                )

    def test_locate_premise_quote_never_searches_another_paragraph(self):
        with self.assertRaises(heinlein_temporal.PremiseRejected):
            heinlein_temporal.locate_premise_quote(WRAPPED[1].text, "red planet")


class PremiseQuarantineTest(unittest.TestCase):
    def test_one_bad_premise_is_set_aside_and_the_others_are_kept(self):
        good = _tool_premise(premise_id="mars", paragraph_id="p00002")
        bad = _tool_premise(premise_id="ship", quote="not there", date="1985")
        analysis = _build(_wrapped_result(good, bad), paragraphs=WRAPPED)

        self.assertEqual(("mars",), tuple(p.premise_id for p in analysis.premises))
        self.assertEqual(1, analysis.quarantined_premise_count)
        self.assertIn("unexpected keys", analysis.premise_quarantine[0].reason)
        self.assertEqual("ship", analysis.premise_quarantine[0].premise_id)
        self.assertEqual("present", analysis.essential.status)
        self.assertEqual((), analysis.criterion_adjustments)

    def test_a_present_criterion_left_without_premises_becomes_ambiguous(self):
        bad = _tool_premise(quote="not there")
        analysis = _build(_wrapped_result(bad), paragraphs=WRAPPED)

        self.assertEqual("ambiguous", analysis.essential.status)
        self.assertEqual((), analysis.essential.premise_ids)
        (adjustment,) = analysis.criterion_adjustments
        self.assertEqual(
            ("essential", ("mars",), "present", "ambiguous"),
            (
                adjustment.criterion,
                adjustment.removed_premise_ids,
                adjustment.status_before,
                adjustment.status_after,
            ),
        )

    def test_a_criterion_keeping_some_premises_keeps_its_status(self):
        good = _tool_premise(premise_id="mars", paragraph_id="p00002")
        bad = _tool_premise(premise_id="ship", quote="not there")
        essential = {
            "status": "present",
            "premise_ids": ["mars", "ship"],
            "rationale": "E.",
        }
        analysis = _build(
            _wrapped_result(good, bad, essential=essential), paragraphs=WRAPPED
        )

        self.assertEqual("present", analysis.essential.status)
        self.assertEqual(("mars",), analysis.essential.premise_ids)
        (adjustment,) = analysis.criterion_adjustments
        self.assertEqual(("ship",), adjustment.removed_premise_ids)
        self.assertEqual("present", adjustment.status_after)

    def test_a_non_present_criterion_is_never_raised(self):
        causal = {"status": "absent", "premise_ids": ["mars"], "rationale": "C."}
        analysis = _build(
            _wrapped_result(
                _tool_premise(quote="not there"),
                essential={"status": "ambiguous", "premise_ids": [], "rationale": ""},
                causal=causal,
            ),
            paragraphs=WRAPPED,
        )

        self.assertEqual("absent", analysis.causal.status)
        self.assertEqual((), analysis.causal.premise_ids)

    def test_an_invented_premise_id_still_fails_the_response(self):
        essential = {"status": "present", "premise_ids": ["nope"], "rationale": ""}
        with self.assertRaises(ValueError):
            _build(
                _wrapped_result(
                    _tool_premise(paragraph_id="p00002"), essential=essential
                ),
                paragraphs=WRAPPED,
            )

    def test_a_repeated_premise_id_is_quarantined(self):
        first = _tool_premise(paragraph_id="p00002")
        analysis = _build(_wrapped_result(first, dict(first)), paragraphs=WRAPPED)

        self.assertEqual(1, len(analysis.premises))
        self.assertEqual(
            heinlein_temporal.REASON_DUPLICATE_ID,
            analysis.premise_quarantine[0].reason,
        )

    def test_a_premise_that_is_not_an_object_is_quarantined(self):
        essential = {"status": "absent", "premise_ids": [], "rationale": ""}
        analysis = _build(
            _wrapped_result("not a premise", essential=essential), paragraphs=WRAPPED
        )

        self.assertIsNone(analysis.premise_quarantine[0].premise_id)
        self.assertEqual(
            "premise must be an object", analysis.premise_quarantine[0].reason
        )

    def test_quarantine_and_match_notes_round_trip_and_validate(self):
        good = _tool_premise(premise_id="mars", paragraph_id="p2", quote='"blue mist"')
        bad = _tool_premise(premise_id="ship", quote="not there")
        essential = {"status": "present", "premise_ids": ["ship"], "rationale": "E."}
        analysis = _build(
            _wrapped_result(good, bad, essential=essential), paragraphs=WRAPPED
        )

        data = analysis.to_dict()
        self.assertEqual(1, len(data["premise_quarantine"]))
        self.assertEqual(1, len(data["criterion_adjustments"]))
        self.assertEqual(2, len(data["premises"][0]["anchor"]["match_notes"]))
        rebuilt = heinlein_temporal.analysis_from_dict(data)
        self.assertEqual(data, rebuilt.to_dict())

    def test_a_record_without_quarantine_omits_the_new_keys(self):
        data = _build(_tool_result()).to_dict()

        self.assertNotIn("premise_quarantine", data)
        self.assertNotIn("criterion_adjustments", data)

    def test_an_adjustment_must_agree_with_the_record(self):
        data = _build(
            _wrapped_result(_tool_premise(quote="not there")), paragraphs=WRAPPED
        ).to_dict()
        for field, value in (
            ("status_after", "present"),
            ("removed_premise_ids", ["other"]),
        ):
            broken = json.loads(json.dumps(data))
            broken["criterion_adjustments"][0][field] = value
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    heinlein_temporal.analysis_from_dict(broken)


class SelfReviewFollowUpTest(unittest.TestCase):
    """Edge cases found by the pre-PR review of WI-SF-0137."""

    def test_a_value_of_the_wrong_type_quarantines_only_that_premise(self):
        period = {
            "from": None,
            "to": None,
            "standing": ["open"],
            "evidence_kind": "real_world",
            "source": "S.",
        }
        for bad in (
            _tool_premise(materiality=["central"]),
            _tool_premise(kind={"x": 1}),
            _tool_premise(novel_at_composition=["true"]),
            _tool_premise(timeline=[period]),
        ):
            with self.subTest(bad=bad):
                _assert_quarantined(self, _tool_result(premises=[bad]), "wrong type")

    def test_only_spaces_tabs_and_line_breaks_count_as_spacing(self):
        text = "He said hello\tthere\nworld."
        self.assertEqual(
            (0, len(text), (heinlein_temporal.NOTE_SPACING,)),
            heinlein_temporal.locate_premise_quote(text, "He said hello there world."),
        )
        for other in (" ", "\x1c", " "):
            with self.subTest(character=repr(other)):
                with self.assertRaises(heinlein_temporal.PremiseRejected):
                    heinlein_temporal.locate_premise_quote(
                        f"hello{other}there", "hello there"
                    )

    def test_only_ids_with_fewer_digits_are_padded(self):
        analysis = _build(
            _wrapped_result(_tool_premise(paragraph_id="p000002", quote="blue mist")),
            paragraphs=WRAPPED,
        )

        self.assertEqual(
            heinlein_temporal.REASON_UNKNOWN_PARAGRAPH,
            analysis.premise_quarantine[0].reason,
        )

    def test_spacing_dropped_outside_the_quotation_marks_is_noted(self):
        _, _, notes = heinlein_temporal.locate_premise_quote(
            "Mars was a world of blue mist.", '"blue mist"  '
        )

        self.assertEqual(
            (heinlein_temporal.NOTE_WRAPPING_QUOTES, heinlein_temporal.NOTE_SPACING),
            notes,
        )

    def test_a_spaced_ellipsis_has_the_ellipsis_reason(self):
        with self.assertRaises(heinlein_temporal.PremiseRejected) as caught:
            heinlein_temporal.locate_premise_quote("Mars was blue.", "Mars . . . blue")

        self.assertEqual(heinlein_temporal.REASON_ELLIPSIS, str(caught.exception))

    def test_the_record_rejects_adjustments_the_builder_never_makes(self):
        good = _tool_premise(premise_id="mars", paragraph_id="p00002")
        bad = _tool_premise(premise_id="ship", quote="not there")
        essential = {
            "status": "present",
            "premise_ids": ["mars", "ship"],
            "rationale": "E.",
        }
        data = _build(
            _wrapped_result(good, bad, essential=essential), paragraphs=WRAPPED
        ).to_dict()
        lowered = json.loads(json.dumps(data))
        lowered["criterion_adjustments"][0]["status_after"] = "ambiguous"
        lowered["assessment"]["essential_as_written"]["status"] = "ambiguous"
        removes_kept = json.loads(json.dumps(data))
        removes_kept["premise_quarantine"].append(
            {"reason": "r", "premise": {"premise_id": "mars"}}
        )
        removes_kept["criterion_adjustments"][0]["removed_premise_ids"] = [
            "ship",
            "mars",
        ]
        for name, broken in (("lowered", lowered), ("kept", removes_kept)):
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    heinlein_temporal.analysis_from_dict(broken)


# --- WI-SF-0138: the no_evidence standing and the timeline source check ---

V1_FIXTURE = (
    pathlib.Path(__file__).parent / "fixtures" / "heinlein_temporal_v1_record.json"
)

# The Blue Cross, WI-SF-0131 trial 1: the paragraph text around the Valentin
# premise, exactly as the story prepares it (a line break and indentation).
VALENTIN_TEXT = (
    "For this was Valentin himself, the\n      head of the Paris police and the "
    "most famous investigator of the world;"
)
VALENTIN_PARAGRAPHS = (_Paragraph("p00001", 900, "He was a man. " + VALENTIN_TEXT),)


def _valentin_premise(**period_overrides):
    """The trial-1 Valentin premise, as the model returned it, in the v2 schema."""

    period = {
        "from": None,
        "source": "story",
        "standing": "supported",
        "to": None,
        "evidence_kind": "real_world",
    }
    period.update(period_overrides)
    return {
        "claim": "Valentin is the head of the Paris police and a famous investigator.",
        "dated_prediction": None,
        "kind": "counterfactual_divergence",
        "materiality": "central",
        "novel_at_composition": "true",
        "paragraph_id": "p00001",
        "premise_id": "premise-1",
        "quote": (
            "For this was Valentin himself, the head of the Paris police and the "
            "most famous investigator of the world;"
        ),
        "timeline": [period],
    }


def _valentin_build(**period_overrides):
    return _build(
        _tool_result(
            premises=[_valentin_premise(**period_overrides)],
            essential={
                "status": "present",
                "premise_ids": ["premise-1"],
                "rationale": "E.",
            },
        ),
        paragraphs=VALENTIN_PARAGRAPHS,
        composition=_interval("1910", "1910"),
    )


_NO_CRITERION = {"status": "absent", "premise_ids": [], "rationale": "E."}


def _no_evidence(start=None, end=None, note="no real-world evidence known"):
    return heinlein_temporal.StandingPeriod(
        standing="no_evidence", from_date=start, to_date=end, note=note
    )


class NoEvidenceStandingTest(unittest.TestCase):
    def test_r2_no_evidence_is_not_assessable_unless_contradicted_too(self):
        status = heinlein_temporal.status_from_standings
        self.assertEqual("not_assessable", status(("no_evidence",)))
        for other in ("supported", "open", "contested"):
            with self.subTest(other=other):
                self.assertEqual("not_assessable", status(("no_evidence", other)))
        self.assertEqual("ambiguous", status(("no_evidence", "contradicted")))
        self.assertEqual("ambiguous", status(("open", "no_evidence", "contradicted")))

    def test_r2_over_an_interval_and_today(self):
        timeline = (
            _no_evidence(None, "1965-06"),
            _period("contradicted", "1965-07", None),
        )
        premise = _premise(timeline=timeline)

        self.assertEqual(
            "not_assessable",
            heinlein_temporal.status_as_written(
                premise, _interval("1957", "1957"), ANALYSIS_DATE
            ),
        )
        self.assertEqual(
            "ambiguous",
            heinlein_temporal.status_as_written(
                premise, _interval("1960", "1970"), ANALYSIS_DATE
            ),
        )
        self.assertEqual(
            "absent", heinlein_temporal.status_today(premise, ANALYSIS_DATE, None)
        )

    def test_r3_any_no_evidence_end_is_not_assessable(self):
        for timeline in (
            (_no_evidence(),),
            (_no_evidence(None, "1965-06"), _period("supported", "1965-07", None)),
            (_period("open", None, "1965-06"), _no_evidence("1965-07", None)),
        ):
            with self.subTest(timeline=timeline):
                self.assertEqual(
                    "not_assessable",
                    heinlein_temporal.relation_to_today(
                        _premise(timeline=timeline),
                        _interval("1957", "1957"),
                        ANALYSIS_DATE,
                        None,
                    ),
                )

    def test_r6_no_evidence_makes_a_premise_speculative(self):
        premise = _premise(timeline=(_no_evidence(),), novel="false")

        self.assertTrue(
            heinlein_temporal.is_speculative(
                premise, _interval("1957", "1957"), ANALYSIS_DATE
            )
        )
        flag = heinlein_temporal.speculative_flag(
            (premise,), _interval("1957", "1957"), ANALYSIS_DATE
        )
        self.assertEqual({"central": 1, "substantial": 0}, flag["by_materiality"])

    def test_a_record_with_no_evidence_is_undetermined_and_round_trips(self):
        analysis = _analysis(premises=(_premise(timeline=(_no_evidence(),)),))
        data = analysis.to_dict()

        self.assertEqual("ambiguous", data["assessment"]["plausible_as_written"])
        self.assertEqual("undetermined", data["assessment"]["category"])
        self.assertEqual(
            "not_assessable", data["assessment"]["per_premise"][0]["relation"]
        )
        self.assertEqual(
            data, heinlein_temporal.analysis_from_dict(copy.deepcopy(data)).to_dict()
        )

    def test_a_no_evidence_period_needs_a_note(self):
        with self.assertRaises(ValueError):
            _no_evidence(note="")

    def test_only_a_real_world_source_can_carry_another_standing(self):
        for kind in ("story", "author_invention", "none_known"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                heinlein_temporal.StandingPeriod(
                    standing="supported", evidence_kind=kind, source="S."
                )
        heinlein_temporal.StandingPeriod(
            standing="supported", evidence_kind="real_world", source="S."
        )
        with self.assertRaises(ValueError):
            heinlein_temporal.StandingPeriod(
                standing="supported", evidence_kind="hearsay", source="S."
            )

    def test_unset_new_fields_are_omitted_so_v1_periods_serialize_as_before(self):
        self.assertEqual(
            {"from", "to", "standing", "basis", "source"},
            set(_period("supported").to_dict()),
        )
        self.assertEqual(
            {"from", "to", "standing", "basis", "source", "note"},
            set(_no_evidence().to_dict()),
        )


class TimelineSourceCheckTest(unittest.TestCase):
    def test_the_trial_1_valentin_premise_is_stored_as_no_evidence(self):
        analysis = _valentin_build()
        period = analysis.premises[0].timeline[0]

        self.assertEqual("no_evidence", period.standing)
        self.assertEqual("real_world", period.evidence_kind)
        self.assertEqual("story", period.source)
        self.assertEqual(
            heinlein_temporal.NOTE_SOURCE_TEXT_NAMES_STORY + "; the model gave "
            "'supported'",
            period.note,
        )
        per_premise = analysis.assessment()["per_premise"][0]
        self.assertEqual("not_assessable", per_premise["status_as_written"])
        self.assertEqual("not_assessable", per_premise["relation"])

    def test_every_non_real_world_kind_becomes_no_evidence_with_its_note(self):
        for kind, note in (
            ("story", heinlein_temporal.NOTE_SOURCE_IS_STORY),
            ("author_invention", heinlein_temporal.NOTE_SOURCE_IS_AUTHOR),
            ("none_known", heinlein_temporal.NOTE_NO_SOURCE_KNOWN),
        ):
            for standing in ("supported", "open", "contradicted"):
                with self.subTest(kind=kind, standing=standing):
                    period = (
                        _valentin_build(
                            evidence_kind=kind,
                            standing=standing,
                            source="Mariner 4 flyby, July 1965",
                        )
                        .premises[0]
                        .timeline[0]
                    )
                    self.assertEqual("no_evidence", period.standing)
                    self.assertEqual(kind, period.evidence_kind)
                    self.assertEqual(
                        f"{note}; the model gave {standing!r}", period.note
                    )

    def test_source_texts_seen_in_the_trial_results_are_recognized(self):
        for source in (
            "story",
            "story text",
            "Fictional narrative",
            "Andersen's story, 1845",
            "Author's creation",
            "Author's speculation, 1953-07",
        ):
            with self.subTest(source=source):
                self.assertTrue(heinlein_temporal.source_names_story(source))
                period = _valentin_build(source=source).premises[0].timeline[0]
                self.assertEqual("no_evidence", period.standing)
        for source in (
            "Historical record",
            "U.S. presidential records, 1861-1865",
            "Bathurst vanished in November 1809",
            "Mariner 4 flyby, July 1965",
            # Real sources that merely contain a story word (self-review).
            "New York Times news story on Sputnik, October 1957",
            "Astounding Science Fiction, March 1944",
            "Herodotus' narrative",
            "The Story-Teller, September 1910",
        ):
            with self.subTest(source=source):
                self.assertFalse(heinlein_temporal.source_names_story(source))
                period = _valentin_build(source=source).premises[0].timeline[0]
                self.assertEqual("supported", period.standing)
                self.assertEqual("", period.note)

    def test_a_no_evidence_answer_is_kept_with_a_note(self):
        period = (
            _valentin_build(
                standing="no_evidence",
                evidence_kind="none_known",
                source="no real-world evidence known",
            )
            .premises[0]
            .timeline[0]
        )
        self.assertEqual("no_evidence", period.standing)
        self.assertEqual(heinlein_temporal.NOTE_NO_SOURCE_KNOWN, period.note)

        period = (
            _valentin_build(standing="no_evidence", source="Census of 1900")
            .premises[0]
            .timeline[0]
        )
        self.assertEqual(heinlein_temporal.NOTE_MODEL_NO_EVIDENCE, period.note)

    def test_evidence_kind_is_required_and_checked(self):
        missing = _valentin_premise()
        del missing["timeline"][0]["evidence_kind"]
        _assert_quarantined(
            self,
            _tool_result(premises=[missing], essential=_NO_CRITERION),
            "missing keys",
            paragraphs=VALENTIN_PARAGRAPHS,
        )
        _assert_quarantined(
            self,
            _tool_result(
                premises=[_valentin_premise(evidence_kind="hearsay")],
                essential=_NO_CRITERION,
            ),
            "evidence_kind",
            paragraphs=VALENTIN_PARAGRAPHS,
        )

    def test_a_built_record_round_trips_and_validates_in_a_sidecar(self):
        analysis = _valentin_build()
        data = pipeline.assemble_sidecar_data(
            _inputs(with_temporal=True, analysis=analysis)
        )

        self.assertTrue(sidecar.validate_sidecar(data).valid)
        stored = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("heinlein-temporal-v2", stored["provenance"]["rubric_version"])
        self.assertEqual(
            stored,
            heinlein_temporal.analysis_from_dict(copy.deepcopy(stored)).to_dict(),
        )


class RubricVersionCompatibilityTest(unittest.TestCase):
    def _v1(self):
        data = json.loads(V1_FIXTURE.read_text(encoding="utf-8"))
        return data["record"]

    def test_the_copied_v1_record_parses_unchanged(self):
        record = self._v1()
        self.assertEqual("heinlein-temporal-v1", record["provenance"]["rubric_version"])
        # The fixture's kept period cites the story as supported, which a new
        # answer would store as no_evidence; reading never re-checks it.
        period = record["premises"][0]["timeline"][0]
        self.assertEqual(("supported", "story"), (period["standing"], period["source"]))

        rebuilt = heinlein_temporal.analysis_from_dict(copy.deepcopy(record))

        self.assertEqual(record, rebuilt.to_dict())

    def test_the_copied_v1_record_validates_in_a_sidecar(self):
        record = self._v1()
        rebuilt = heinlein_temporal.analysis_from_dict(copy.deepcopy(record))
        inputs = dataclasses.replace(
            _inputs(with_temporal=True, analysis=rebuilt),
            story_hash=record["story_hash"],
            evidence_sets=(
                dataclasses.replace(
                    _evidence_set(),
                    evidence_set_id=record["evidence_set_id"],
                    story_hash=record["story_hash"],
                ),
            ),
        )
        data = pipeline.assemble_sidecar_data(inputs)

        result = sidecar.validate_sidecar(data)
        self.assertTrue(result.valid, [f.message for f in result.findings])
        self.assertEqual(record, data["analyses"]["heinlein_temporal"][0])

    def test_a_v1_record_cannot_use_the_v2_additions(self):
        record = self._v1()
        for edit in (
            lambda p: p.update(standing="no_evidence", note="n"),
            lambda p: p.update(evidence_kind="real_world"),
            lambda p: p.update(note="n"),
        ):
            broken = copy.deepcopy(record)
            edit(broken["premises"][0]["timeline"][0])
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                heinlein_temporal.analysis_from_dict(broken)

    def test_an_unknown_rubric_version_is_rejected_by_the_validator(self):
        data = pipeline.assemble_sidecar_data(_inputs(with_temporal=True))
        data["analyses"]["heinlein_temporal"][0]["provenance"][
            "rubric_version"
        ] = "heinlein-temporal-v9"

        kinds = {f.kind for f in sidecar.validate_sidecar(data).findings}
        self.assertIn("invalid_rubric_version", kinds)
