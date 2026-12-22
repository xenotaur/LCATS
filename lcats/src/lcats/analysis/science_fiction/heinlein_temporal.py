"""Date-aware Heinlein record: premises judged against the author's world.

This module implements the contract and the deterministic derivations of
``PROP-LCATS-HEINLEIN-TEMPORAL-REFERENCE``. It makes no model call. A later
stage supplies the model-asserted inputs (premises with standing timelines, a
composition interval, and the ``essential`` and ``causal`` statuses); every
status, relation, flag, profile category and verdict below is derived by
Python from those inputs, so a stored derived value can always be re-derived
and checked.

The five-criterion ``heinlein-five-v1`` record is unchanged and still the
source of ``human``. The record validators treat ``human``, ``existing_statuses``
and the premise anchors as stored inputs and check only their shape. The
stage that produces a record does the matching (WI-SF-0127): ``borrow_human``
copies ``human`` from the selected Heinlein analysis, and ``build_analysis``
anchors each premise to a quote found in the cited story paragraph. Rule
numbers (R1 to R8) and decision numbers (D1 to D9) refer to the proposal.

Profile category names (R7). The machine tokens are stored in the record; the
plain names are what reports and documentation show. The table that derives
them is ``profile_category``:

=========================================  ============================================
Token                                      Name (plausibility as written P1, today P3)
=========================================  ============================================
``evergreen``                              evergreen (P1 present, P3 present)
``overtaken``                              overtaken (P1 present, P3 absent)
``plausible_when_written_today_undetermined``
                                           plausible when written, today undetermined
                                           (P1 present, P3 ambiguous or not assessable)
``plausible_only_in_retrospect``           plausible only in retrospect
                                           (P1 absent, P3 present)
``fails_when_written``                     fails when written (P1 absent, P3 not present)
``undetermined``                           undetermined (P1 ambiguous or not assessable)
``not_applicable``                         not applicable (no speculative premises)
=========================================  ============================================
"""

from __future__ import annotations

import calendar
import dataclasses
import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from lcats.analysis.science_fiction import models

# v2 (WI-SF-0138) adds the ``no_evidence`` standing and, on a timeline period,
# an ``evidence_kind`` and a ``note``. Records written as v1 still parse and
# validate unchanged; a v1 record never uses any of the three.
TEMPORAL_RUBRIC_VERSION = "heinlein-temporal-v2"
TEMPORAL_RUBRIC_VERSION_V1 = "heinlein-temporal-v1"
TEMPORAL_RUBRIC_VERSIONS = frozenset(
    {TEMPORAL_RUBRIC_VERSION_V1, TEMPORAL_RUBRIC_VERSION}
)

PREMISE_KINDS = frozenset({"ordinary", "counterfactual_divergence"})
# ``no_evidence`` (R1, amended 2026-12-22): no real-world evidence is known for
# the claim in that period. It is not ``unknown`` novelty and not an unknown
# composition date.
NO_EVIDENCE = "no_evidence"
EVIDENCED_STANDINGS = frozenset({"supported", "open", "contested", "contradicted"})
STANDINGS = EVIDENCED_STANDINGS | {NO_EVIDENCE}
# What a timeline period's source is (WI-SF-0138). These are not the
# composition-date ``SOURCE_KINDS`` below:
#   real_world        a real-world record, publication, discovery or event;
#   story             the story itself;
#   author_invention  the author's invention or speculation;
#   none_known        no source is known.
# Only ``real_world`` can support a standing; any other kind is stored as
# ``no_evidence`` with a note saying why.
EVIDENCE_KIND_REAL_WORLD = "real_world"
EVIDENCE_KIND_STORY = "story"
EVIDENCE_KIND_AUTHOR_INVENTION = "author_invention"
EVIDENCE_KIND_NONE_KNOWN = "none_known"
EVIDENCE_KINDS = frozenset(
    {
        EVIDENCE_KIND_REAL_WORLD,
        EVIDENCE_KIND_STORY,
        EVIDENCE_KIND_AUTHOR_INVENTION,
        EVIDENCE_KIND_NONE_KNOWN,
    }
)
BASES = frozenset({"model_asserted", "table_confirmed", "owner_supplied"})
NOVELTY_VALUES = frozenset({"true", "false", "unknown"})
RELATIONS = frozenset(
    {"stable", "still_open", "realized", "falsified", "not_assessable"}
)
SOURCE_KINDS = frozenset(
    {"owner_supplied", "bibliographic", "author_lifespan", "internal_evidence"}
)
COUNTED_MATERIALITY = frozenset({"central", "substantial"})
# The borrowed ``human`` status adds one value to the decision states: the
# existing record may be missing or failed (R8).
NOT_COMPUTED = "not_computed"
HUMAN_STATUSES = models.DECISION_STATES | {NOT_COMPUTED}

TODAY_REASON_ALL_EXPIRED = "all_counted_expired"

# Outcomes of auditing a model-asserted premise against the curated fact table
# (R10, WI-SF-0129). The audit only reports: it never changes a derived status.
AUDIT_OUTCOMES = frozenset(
    {"table_confirmed", "disagreement", "ambiguous_match", "not_comparable"}
)

CATEGORY_EVERGREEN = "evergreen"
CATEGORY_OVERTAKEN = "overtaken"
CATEGORY_WHEN_WRITTEN_TODAY_UNDETERMINED = "plausible_when_written_today_undetermined"
CATEGORY_ONLY_IN_RETROSPECT = "plausible_only_in_retrospect"
CATEGORY_FAILS_WHEN_WRITTEN = "fails_when_written"
CATEGORY_UNDETERMINED = "undetermined"
CATEGORY_NOT_APPLICABLE = "not_applicable"
PROFILE_CATEGORIES = frozenset(
    {
        CATEGORY_EVERGREEN,
        CATEGORY_OVERTAKEN,
        CATEGORY_WHEN_WRITTEN_TODAY_UNDETERMINED,
        CATEGORY_ONLY_IN_RETROSPECT,
        CATEGORY_FAILS_WHEN_WRITTEN,
        CATEGORY_UNDETERMINED,
        CATEGORY_NOT_APPLICABLE,
    }
)

_DATE_PATTERN = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", re.ASCII)
_UNSETTLED = frozenset({"open", "contested"})
_NEG_INF = -(10**9)
_POS_INF = 10**9


def _require_non_empty_string(value: Any, field_name: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field_name} must be a non-empty string")


def _require_choice(value: Any, choices: frozenset[str], field_name: str) -> None:
    if value not in choices:
        raise ValueError(f"{field_name} must be one of {sorted(choices)!r}")


def _require_unique_strings(values: tuple[str, ...], field_name: str) -> None:
    for value in values:
        _require_non_empty_string(value, field_name)
    if len(set(values)) != len(values):
        raise ValueError(f"{field_name} must be unique")


# --- dates --------------------------------------------------------------


def month_range(text: str) -> tuple[int, int]:
    """Return the inclusive month-index range a date covers.

    A bare year covers all twelve of its months (R1); a year and month, or a
    full date, covers its one month. Indexes compare directly, so two
    boundaries are always compared at the finer granularity both give.
    """

    match = _DATE_PATTERN.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise ValueError(f"invalid date {text!r}; expected YYYY, YYYY-MM or YYYY-MM-DD")
    year = int(match.group(1))
    month = match.group(2)
    if month is None:
        return year * 12, year * 12 + 11
    if not 1 <= int(month) <= 12:
        raise ValueError(f"invalid month in date {text!r}")
    day = match.group(3)
    if (
        day is not None
        and not 1 <= int(day) <= calendar.monthrange(year, int(month))[1]
    ):
        raise ValueError(f"invalid day in date {text!r}")
    index = year * 12 + int(month) - 1
    return index, index


# --- records ------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class StandingPeriod:
    """One period of a premise's standing timeline (R1)."""

    standing: str
    basis: str = "model_asserted"
    from_date: str | None = None
    to_date: str | None = None
    source: str = ""
    # WI-SF-0138: appended last and omitted from the serialized form when unset,
    # so a v1 period is byte-identical to one written before them.
    evidence_kind: str | None = None
    note: str = ""

    def __post_init__(self) -> None:
        _require_choice(self.standing, STANDINGS, "standing")
        _require_choice(self.basis, BASES, "basis")
        if not isinstance(self.source, str):
            raise ValueError("source must be a string")
        if self.evidence_kind is not None:
            _require_choice(self.evidence_kind, EVIDENCE_KINDS, "evidence_kind")
            if (
                self.evidence_kind != EVIDENCE_KIND_REAL_WORLD
                and self.standing != NO_EVIDENCE
            ):
                raise ValueError(
                    f"a period whose evidence_kind is {self.evidence_kind!r} "
                    "must have the no_evidence standing"
                )
        if not isinstance(self.note, str):
            raise ValueError("note must be a string")
        if self.standing == NO_EVIDENCE and not self.note:
            raise ValueError("a no_evidence period needs a note saying why")
        for value in (self.from_date, self.to_date):
            if value is not None:
                month_range(value)
        if self.start > self.end:
            raise ValueError("a standing period must not end before it starts")

    @property
    def start(self) -> int:
        return _NEG_INF if self.from_date is None else month_range(self.from_date)[0]

    @property
    def end(self) -> int:
        return _POS_INF if self.to_date is None else month_range(self.to_date)[1]

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "from": self.from_date,
            "to": self.to_date,
            "standing": self.standing,
            "basis": self.basis,
            "source": self.source,
        }
        if self.evidence_kind is not None:
            data["evidence_kind"] = self.evidence_kind
        if self.note:
            data["note"] = self.note
        return data


def _boundary_is_compatible(end_date: str, start_date: str) -> bool:
    """True when two boundaries sharing a month do not actually overlap."""

    if start_date == end_date:
        return True
    day_precision = len(end_date) == 10 and len(start_date) == 10
    return day_precision and start_date > end_date


def validate_timeline(timeline: tuple[StandingPeriod, ...]) -> None:
    """Require an ordered timeline that covers all time without a gap (R1).

    An empty timeline is valid and means the model cannot state the premise's
    timeline at all (R2): every status derived from it is ``not_assessable``
    and the premise is never counted as supported.
    """

    if not timeline:
        return
    if timeline[0].from_date is not None or timeline[-1].to_date is not None:
        raise ValueError("a standing timeline must cover all time (open at both ends)")
    for previous, current in zip(timeline, timeline[1:], strict=False):
        if previous.to_date is None or current.from_date is None:
            raise ValueError(
                "only the first period may be open at the start and the last at the end"
            )
        if current.start < previous.start:
            raise ValueError("standing periods must be ordered by start")
        if current.start > previous.end + 1:
            raise ValueError("standing periods must not leave a gap")
        # Periods may only share a month where they name the same boundary
        # (previous ``to`` equals next ``from``) or, at day precision, where the
        # next period begins on a later day than the previous one ends. Any
        # other overlap is a malformed timeline.
        if current.start <= previous.end and not _boundary_is_compatible(
            previous.to_date, current.from_date
        ):
            raise ValueError("standing periods must not overlap")


@dataclasses.dataclass(frozen=True)
class DatedPrediction:
    """A claim that a stated date will bring something about (R5)."""

    date: str
    claim: str

    def __post_init__(self) -> None:
        month_range(self.date)
        _require_non_empty_string(self.claim, "claim")

    def to_dict(self) -> dict[str, str]:
        return {"date": self.date, "claim": self.claim}


@dataclasses.dataclass(frozen=True)
class PremiseAnchor:
    """Where in the story a premise is grounded."""

    offset: int
    quote: str
    # How the model's quote was matched when it was not an exact copy (WI-SF-0137).
    # Appended last and omitted from the serialized form when empty, so an
    # exactly matched anchor is byte-identical to one written before it.
    match_notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.offset, int)
            or isinstance(self.offset, bool)
            or self.offset < 0
        ):
            raise ValueError("anchor offset must be a non-negative integer")
        _require_non_empty_string(self.quote, "quote")
        if not isinstance(self.match_notes, tuple):
            raise ValueError("match_notes must be a tuple of strings")
        for note in self.match_notes:
            _require_non_empty_string(note, "match note")
        _require_unique_strings(self.match_notes, "match note")

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"offset": self.offset, "quote": self.quote}
        if self.match_notes:
            data["match_notes"] = list(self.match_notes)
        return data


@dataclasses.dataclass(frozen=True)
class Premise:
    """A material factual premise the story relies on (D2, R1, R4)."""

    premise_id: str
    claim: str
    anchor: PremiseAnchor
    materiality: str
    novel_at_composition: str
    timeline: tuple[StandingPeriod, ...]
    kind: str = "ordinary"
    dated_prediction: DatedPrediction | None = None

    def __post_init__(self) -> None:
        _require_non_empty_string(self.premise_id, "premise_id")
        _require_non_empty_string(self.claim, "claim")
        _require_choice(self.kind, PREMISE_KINDS, "kind")
        _require_choice(self.materiality, models.MATERIALITY_STATES, "materiality")
        _require_choice(
            self.novel_at_composition, NOVELTY_VALUES, "novel_at_composition"
        )
        if (
            self.kind == "counterfactual_divergence"
            and self.novel_at_composition != "true"
        ):
            # A stipulated departure from the author's real history is novel by
            # definition (R4); its timeline describes its enabling mechanism (R1).
            raise ValueError("a counterfactual_divergence premise must be novel")
        validate_timeline(self.timeline)

    @property
    def timeline_known(self) -> bool:
        """False when the model could not state the timeline at all (R2)."""

        return bool(self.timeline)

    @property
    def counted(self) -> bool:
        """Only central and substantial premises count (D2)."""

        return self.materiality in COUNTED_MATERIALITY

    def to_dict(self) -> dict[str, Any]:
        return {
            "premise_id": self.premise_id,
            "kind": self.kind,
            "claim": self.claim,
            "anchor": self.anchor.to_dict(),
            "materiality": self.materiality,
            "novel_at_composition": self.novel_at_composition,
            "dated_prediction": (
                None
                if self.dated_prediction is None
                else self.dated_prediction.to_dict()
            ),
            "timeline": [period.to_dict() for period in self.timeline],
        }


@dataclasses.dataclass(frozen=True)
class CompositionSource:
    """One source of the composition-date interval (D4)."""

    kind: str
    value: str
    basis: str
    hard_bound: bool = False
    confidence: float | None = None

    def __post_init__(self) -> None:
        _require_choice(self.kind, SOURCE_KINDS, "kind")
        _require_non_empty_string(self.value, "value")
        _require_non_empty_string(self.basis, "basis")
        if self.confidence is not None and (
            isinstance(self.confidence, bool)
            or not isinstance(self.confidence, int | float)
            or not 0.0 <= self.confidence <= 1.0
        ):
            raise ValueError("confidence must be a number between 0 and 1")
        if not isinstance(self.hard_bound, bool):
            raise ValueError("hard_bound must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "value": self.value,
            "hard_bound": self.hard_bound,
            "basis": self.basis,
            "confidence": self.confidence,
        }


@dataclasses.dataclass(frozen=True)
class CompositionInterval:
    """The interval in which the story was composed; unknown ends stay null (D4)."""

    earliest: str | None = None
    latest: str | None = None
    sources: tuple[CompositionSource, ...] = ()
    override: bool = False
    caveats: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for value in (self.earliest, self.latest):
            if value is not None:
                month_range(value)
        if not isinstance(self.override, bool):
            raise ValueError("override must be a boolean")
        if not all(isinstance(caveat, str) for caveat in self.caveats):
            raise ValueError("caveats must be strings")
        if self.start > self.end:
            raise ValueError("the composition interval must not end before it starts")

    @property
    def start(self) -> int:
        return _NEG_INF if self.earliest is None else month_range(self.earliest)[0]

    @property
    def end(self) -> int:
        return _POS_INF if self.latest is None else month_range(self.latest)[1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "earliest": self.earliest,
            "latest": self.latest,
            "sources": [source.to_dict() for source in self.sources],
            "override": self.override,
            "caveats": list(self.caveats),
        }


@dataclasses.dataclass(frozen=True)
class CriterionAssessment:
    """A model-assessed criterion status that cites the premises it rests on (R8, R9)."""

    status: str
    premise_ids: tuple[str, ...] = ()
    rationale: str = ""

    def __post_init__(self) -> None:
        _require_choice(self.status, models.DECISION_STATES, "status")
        _require_unique_strings(self.premise_ids, "premise_ids")
        if not isinstance(self.rationale, str):
            raise ValueError("rationale must be a string")
        if self.status == "present" and not self.premise_ids:
            raise ValueError("a present criterion must cite supporting premises")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "premise_ids": list(self.premise_ids),
            "rationale": self.rationale,
        }


@dataclasses.dataclass(frozen=True)
class BorrowedHuman:
    """The ``human`` status taken from the existing Heinlein record (R8)."""

    status: str = NOT_COMPUTED
    source_heinlein_analysis_id: str | None = None

    def __post_init__(self) -> None:
        _require_choice(self.status, HUMAN_STATUSES, "status")
        if self.status != NOT_COMPUTED:
            _require_non_empty_string(
                self.source_heinlein_analysis_id or "", "source_heinlein_analysis_id"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source_heinlein_analysis_id": self.source_heinlein_analysis_id,
        }


# --- derivations --------------------------------------------------------


def _analysis_month(analysis_date: str) -> int:
    return month_range(analysis_date)[0]


def standings_over(
    timeline: tuple[StandingPeriod, ...], start: int, end: int
) -> tuple[str, ...]:
    """Return the standings of every period that overlaps ``[start, end]``.

    Touching boundaries overlap (R2).
    """

    return tuple(
        period.standing
        for period in timeline
        if period.start <= end and start <= period.end
    )


def status_from_standings(standings: tuple[str, ...]) -> str:
    """R2: ``present`` if all supported or open, ``absent`` if all contradicted.

    Any other mix, including any ``contested`` period, is ``ambiguous``. A
    ``no_evidence`` period (amended 2026-12-22) gives ``not_assessable``,
    unless a ``contradicted`` period overlaps too, which gives ``ambiguous``.
    """

    if not standings:
        return "not_assessable"
    if NO_EVIDENCE in standings:
        return "ambiguous" if "contradicted" in standings else "not_assessable"
    if all(standing in {"supported", "open"} for standing in standings):
        return "present"
    if all(standing == "contradicted" for standing in standings):
        return "absent"
    return "ambiguous"


def _composition_window(
    composition: CompositionInterval, analysis_date: str
) -> tuple[int, int]:
    """The composition interval, ending at the analysis date when unbounded (R2)."""

    end = (
        _analysis_month(analysis_date)
        if composition.latest is None
        else composition.end
    )
    return composition.start, end


def _unsettled_beyond_cutoff(
    premise: Premise, analysis_date: str, model_knowledge_cutoff: str | None
) -> bool:
    """True when today's standing lies beyond what the model could know (R2).

    A claim whose latest period is ``open`` or ``contested`` may have been
    settled after the cutoff, so its standing today cannot be stated. A
    settled (``supported`` or ``contradicted``) latest period is treated as
    stable; that is a stated limit of the rule, not a guarantee.
    """

    if model_knowledge_cutoff is None or not premise.timeline:
        return False
    if _analysis_month(analysis_date) <= month_range(model_knowledge_cutoff)[1]:
        return False
    return premise.timeline[-1].standing in _UNSETTLED


def status_as_written(
    premise: Premise, composition: CompositionInterval, analysis_date: str
) -> str:
    start, end = _composition_window(composition, analysis_date)
    return status_from_standings(standings_over(premise.timeline, start, end))


def status_today(
    premise: Premise, analysis_date: str, model_knowledge_cutoff: str | None
) -> str:
    if _unsettled_beyond_cutoff(premise, analysis_date, model_knowledge_cutoff):
        return "not_assessable"
    month = _analysis_month(analysis_date)
    return status_from_standings(standings_over(premise.timeline, month, month))


def _single_standing(standings: tuple[str, ...]) -> str | None:
    distinct = set(standings)
    return next(iter(distinct)) if len(distinct) == 1 else None


def relation_to_today(
    premise: Premise,
    composition: CompositionInterval,
    analysis_date: str,
    model_knowledge_cutoff: str | None,
) -> str:
    """R3: derive the outcome relation from the two standings, never the model.

    A ``no_evidence`` standing at either end gives ``not_assessable``.
    """

    start, end = _composition_window(composition, analysis_date)
    written = _single_standing(standings_over(premise.timeline, start, end))
    if _unsettled_beyond_cutoff(premise, analysis_date, model_knowledge_cutoff):
        return "not_assessable"
    month = _analysis_month(analysis_date)
    today = _single_standing(standings_over(premise.timeline, month, month))
    if written is None or today is None or NO_EVIDENCE in {written, today}:
        return "not_assessable"
    pair = (written, today)
    if pair in {("supported", "supported"), ("contradicted", "contradicted")}:
        return "stable"
    if pair == ("open", "open"):
        return "still_open"
    if pair in {("open", "supported"), ("contradicted", "supported")}:
        return "realized"
    if written in {"supported", "open"} and today == "contradicted":
        return "falsified"
    return "not_assessable"


def calendar_expired(premise: Premise, analysis_date: str) -> bool:
    """R5: a dated prediction whose date lies wholly before the analysis month."""

    if premise.dated_prediction is None:
        return False
    return month_range(premise.dated_prediction.date)[1] < _analysis_month(
        analysis_date
    )


def combine_statuses(statuses: tuple[str, ...]) -> str:
    """D5: ``absent`` if any is absent, ``present`` if all are, else ``ambiguous``.

    This mirrors the conjunction in ``models.heinlein_verdict``. An empty set
    is ``present`` vacuously (D7).
    """

    if "absent" in statuses:
        return "absent"
    if all(status == "present" for status in statuses):
        return "present"
    return "ambiguous"


def different_as_written(premises: tuple[Premise, ...]) -> str:
    """R4: ``different`` from the author's real world, never from today's.

    The time of a story's setting is not itself a difference, in either
    direction: only a premise that departs from the author's real world,
    including the author's real past, is novel.
    """

    counted = [premise for premise in premises if premise.counted]
    novelty = [premise.novel_at_composition for premise in counted]
    if "true" in novelty:
        return "present"
    if "unknown" in novelty:
        return "ambiguous"
    return "absent"


def is_speculative(
    premise: Premise, composition: CompositionInterval, analysis_date: str
) -> bool:
    """R6: novel at composition, or not ``supported`` at some date in the interval.

    A ``no_evidence`` period in the interval is not ``supported``, so it makes
    the premise speculative (amended 2026-12-22).
    """

    if premise.novel_at_composition == "true" or not premise.timeline:
        # An unknown timeline is not known to be supported (R2, R6).
        return True
    start, end = _composition_window(composition, analysis_date)
    return any(
        standing != "supported"
        for standing in standings_over(premise.timeline, start, end)
    )


def speculative_flag(
    premises: tuple[Premise, ...], composition: CompositionInterval, analysis_date: str
) -> dict[str, Any]:
    """R6: ``{has, counted, by_materiality}``, before any calendar-expired exclusion."""

    by_materiality = {"central": 0, "substantial": 0}
    for premise in premises:
        if premise.counted and is_speculative(premise, composition, analysis_date):
            by_materiality[premise.materiality] += 1
    counted = sum(by_materiality.values())
    return {"has": counted > 0, "counted": counted, "by_materiality": by_materiality}


def profile_category(
    plausible_written: str, plausible_today: str, speculative: bool
) -> str:
    """R7: derive the profile category from plausibility as written and today."""

    if not speculative:
        return CATEGORY_NOT_APPLICABLE
    if plausible_written in {"ambiguous", "not_assessable"}:
        return CATEGORY_UNDETERMINED
    if plausible_written == "present":
        if plausible_today == "present":
            return CATEGORY_EVERGREEN
        if plausible_today == "absent":
            return CATEGORY_OVERTAKEN
        return CATEGORY_WHEN_WRITTEN_TODAY_UNDETERMINED
    if plausible_today == "present":
        return CATEGORY_ONLY_IN_RETROSPECT
    return CATEGORY_FAILS_WHEN_WRITTEN


def verdict_as_written(statuses: Mapping[str, str]) -> tuple[str, str, list[list[str]]]:
    """R8: the conjunction over five statuses in the author's frame.

    Returns ``(verdict, consistency, violations)``. A prerequisite violation,
    for example ``essential`` present while ``different`` is absent, reports
    ``inconsistent`` and an ``indeterminate`` verdict instead of forcing one.
    A ``not_computed`` status counts as not assessable.
    """

    normalized = {
        criterion_id: (
            "not_assessable"
            if statuses[criterion_id] == NOT_COMPUTED
            else statuses[criterion_id]
        )
        for criterion_id in models.HEINLEIN_CRITERION_IDS
    }
    violations = models.heinlein_dependency_violations(normalized)
    if violations:
        return "indeterminate", "inconsistent", [list(pair) for pair in violations]
    return models.heinlein_verdict(normalized), "consistent", []


def premise_condition(
    premise: Premise, composition: CompositionInterval, analysis_date: str
) -> str | None:
    """State why an as-written status is ambiguous, from the periods it spans."""

    if not premise.timeline:
        return f"{premise.premise_id}: standing timeline could not be determined"
    start, end = _composition_window(composition, analysis_date)
    standings = standings_over(premise.timeline, start, end)
    if status_from_standings(standings) != "ambiguous":
        return None
    spans = [
        f"{period.standing} from {period.from_date or 'the beginning'} "
        f"to {period.to_date or 'now'}"
        for period in premise.timeline
        if period.start <= end and start <= period.end
    ]
    return f"{premise.premise_id}: composition interval spans " + "; ".join(spans)


@dataclasses.dataclass(frozen=True)
class FactAudit:
    """The result of auditing one premise against the curated fact table (R10).

    Only premises that matched a table entry, or that matched more than one, get
    an audit; an unmatched premise gets none and is unaffected. The audit is
    reported alongside the record and never alters a premise's derived status.

    Like ``human`` and ``existing_statuses`` it is a stored annotation: the
    sidecar validator checks its shape and that it cites known premises, but does
    not re-derive it, because the fact table grows and re-deriving would make
    every earlier record look stale each time an entry is added.
    """

    premise_id: str
    outcome: str
    method: str
    fact_id: str | None = None
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty_string(self.premise_id, "premise_id")
        _require_choice(self.outcome, AUDIT_OUTCOMES, "outcome")
        _require_non_empty_string(self.method, "method")
        if self.fact_id is not None:
            _require_non_empty_string(self.fact_id, "fact_id")
        if not isinstance(self.reasons, tuple) or not all(
            isinstance(reason, str) and reason.strip() for reason in self.reasons
        ):
            raise ValueError("reasons must be a tuple of non-empty strings")
        if self.outcome in {"table_confirmed", "disagreement"} and self.fact_id is None:
            raise ValueError(f"a {self.outcome} audit needs a fact_id")

    def to_dict(self) -> dict[str, Any]:
        return {
            "premise_id": self.premise_id,
            "fact_id": self.fact_id,
            "outcome": self.outcome,
            "method": self.method,
            "reasons": list(self.reasons),
        }


def validate_composition_window(
    composition: CompositionInterval, analysis_date: str
) -> None:
    """Reject a composition date after the analysis date (R2).

    A story cannot have been written after the date it is analysed on. Left
    unchecked, an interval starting after the analysis date is inverted once an
    open end is capped at that date, and the premises it covers come out
    ``not_assessable`` with no speculative flag: a misleading
    ``not_applicable`` profile. The analysis month itself is allowed.
    """

    analysis_month = _analysis_month(analysis_date)
    for name, value in (
        ("earliest", composition.earliest),
        ("latest", composition.latest),
    ):
        if value is not None and month_range(value)[0] > analysis_month:
            raise ValueError(
                f"composition {name} {value!r} is after the analysis date "
                f"{analysis_date!r}"
            )


# --- premise quarantine (WI-SF-0137) ------------------------------------

ADJUSTABLE_CRITERIA = frozenset({"essential", "causal"})


def _json_copy(value: Any) -> Any:
    """Copy a JSON-shaped value so a stored record cannot be changed later."""

    if isinstance(value, Mapping):
        return {str(key): _json_copy(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_copy(item) for item in value]
    return value


@dataclasses.dataclass(frozen=True)
class QuarantinedPremise:
    """A premise set aside by itself, kept exactly as the model returned it."""

    reason: str
    premise: Any

    def __post_init__(self) -> None:
        _require_non_empty_string(self.reason, "quarantine reason")
        object.__setattr__(self, "premise", _json_copy(self.premise))

    @property
    def premise_id(self) -> str | None:
        """The returned premise_id when it is a usable string, else None."""

        if isinstance(self.premise, Mapping):
            value = self.premise.get("premise_id")
            if isinstance(value, str) and value:
                return value
        return None

    def to_dict(self) -> dict[str, Any]:
        return {"reason": self.reason, "premise": _json_copy(self.premise)}


@dataclasses.dataclass(frozen=True)
class CriterionAdjustment:
    """A change Python made to a criterion because premises were quarantined.

    Python removes references to quarantined premises and, when a ``present``
    criterion is left with no premise, lowers it to ``ambiguous``. It never
    raises a status.
    """

    criterion: str
    removed_premise_ids: tuple[str, ...]
    status_before: str
    status_after: str
    reason: str

    def __post_init__(self) -> None:
        _require_choice(self.criterion, ADJUSTABLE_CRITERIA, "adjusted criterion")
        if not isinstance(self.removed_premise_ids, tuple) or not (
            self.removed_premise_ids
        ):
            raise ValueError("an adjustment must name the removed premise_ids")
        _require_unique_strings(self.removed_premise_ids, "removed premise_id")
        _require_choice(self.status_before, models.DECISION_STATES, "status_before")
        _require_choice(self.status_after, models.DECISION_STATES, "status_after")
        if self.status_after != self.status_before and not (
            self.status_before == "present" and self.status_after == "ambiguous"
        ):
            raise ValueError("an adjustment may only lower present to ambiguous")
        _require_non_empty_string(self.reason, "adjustment reason")

    def to_dict(self) -> dict[str, Any]:
        return {
            "criterion": self.criterion,
            "removed_premise_ids": list(self.removed_premise_ids),
            "status_before": self.status_before,
            "status_after": self.status_after,
            "reason": self.reason,
        }


def _require_v1_periods(premises: tuple[Premise, ...]) -> None:
    """A v1 record predates ``no_evidence``, evidence kinds and period notes."""

    for premise in premises:
        for period in premise.timeline:
            if (
                period.standing == NO_EVIDENCE
                or period.evidence_kind is not None
                or period.note
            ):
                raise ValueError(
                    f"{premise.premise_id}: a {TEMPORAL_RUBRIC_VERSION_V1} record "
                    "cannot use the no_evidence standing, an evidence_kind or a note"
                )


# --- the analysis record ------------------------------------------------


@dataclasses.dataclass(frozen=True)
class HeinleinTemporalAnalysis:
    """The date-aware Heinlein profile for one story (proposal Record shapes)."""

    analysis_id: str
    story_hash: str
    evidence_set_id: str
    provenance: models.ProvenanceRecord
    analysis_date: str
    premises: tuple[Premise, ...]
    essential: CriterionAssessment
    causal: CriterionAssessment
    human: BorrowedHuman = dataclasses.field(default_factory=BorrowedHuman)
    composition: CompositionInterval = dataclasses.field(
        default_factory=CompositionInterval
    )
    model_knowledge_cutoff: str | None = None
    existing_statuses: Mapping[str, str] = dataclasses.field(default_factory=dict)
    status: str = "complete"
    failures: tuple[models.FailureRecord, ...] = ()
    # Appended last and omitted from the serialized form when empty, so a record
    # the fact table never touched is byte-identical to one written before it.
    fact_audit: tuple[FactAudit, ...] = ()
    # WI-SF-0137: premises set aside one by one and the criterion changes that
    # followed. Appended last and omitted when empty, like ``fact_audit``.
    premise_quarantine: tuple[QuarantinedPremise, ...] = ()
    criterion_adjustments: tuple[CriterionAdjustment, ...] = ()

    def __post_init__(self) -> None:
        _require_non_empty_string(self.analysis_id, "analysis_id")
        _require_non_empty_string(self.story_hash, "story_hash")
        _require_non_empty_string(self.evidence_set_id, "evidence_set_id")
        _require_choice(self.status, models.ANALYSIS_STATES, "status")
        if self.provenance.rubric_version not in TEMPORAL_RUBRIC_VERSIONS:
            raise ValueError(
                "Heinlein temporal analysis must use one of "
                f"{sorted(TEMPORAL_RUBRIC_VERSIONS)!r} provenance"
            )
        if self.provenance.rubric_version == TEMPORAL_RUBRIC_VERSION_V1:
            _require_v1_periods(self.premises)
        month_range(self.analysis_date)
        validate_composition_window(self.composition, self.analysis_date)
        if self.model_knowledge_cutoff is not None:
            month_range(self.model_knowledge_cutoff)
        premise_ids = tuple(premise.premise_id for premise in self.premises)
        _require_unique_strings(premise_ids, "premise_id")
        if not isinstance(self.fact_audit, tuple) or not all(
            isinstance(audit, FactAudit) for audit in self.fact_audit
        ):
            raise ValueError("fact_audit must be a tuple of FactAudit records")
        _require_unique_strings(
            tuple(audit.premise_id for audit in self.fact_audit), "fact_audit premise"
        )
        unknown_audited = {a.premise_id for a in self.fact_audit} - set(premise_ids)
        if unknown_audited:
            raise ValueError(
                f"fact_audit cites unknown premises: {sorted(unknown_audited)!r}"
            )
        for name, criterion in (("essential", self.essential), ("causal", self.causal)):
            unknown = set(criterion.premise_ids) - set(premise_ids)
            if unknown:
                raise ValueError(f"{name} cites unknown premises: {sorted(unknown)!r}")
        self._validate_quarantine()
        existing = dict(self.existing_statuses)
        for criterion_id, value in existing.items():
            _require_choice(
                criterion_id,
                frozenset(models.HEINLEIN_CRITERION_IDS),
                "existing criterion",
            )
            _require_choice(value, models.DECISION_STATES, "existing status")
        object.__setattr__(self, "existing_statuses", MappingProxyType(existing))

    def _validate_quarantine(self) -> None:
        if not isinstance(self.premise_quarantine, tuple) or not all(
            isinstance(item, QuarantinedPremise) for item in self.premise_quarantine
        ):
            raise ValueError("premise_quarantine must be a tuple of QuarantinedPremise")
        if not isinstance(self.criterion_adjustments, tuple) or not all(
            isinstance(item, CriterionAdjustment) for item in self.criterion_adjustments
        ):
            raise ValueError(
                "criterion_adjustments must be a tuple of CriterionAdjustment"
            )
        quarantined = {
            item.premise_id
            for item in self.premise_quarantine
            if item.premise_id is not None
        }
        kept_ids = {premise.premise_id for premise in self.premises}
        criteria = {"essential": self.essential, "causal": self.causal}
        _require_unique_strings(
            tuple(item.criterion for item in self.criterion_adjustments),
            "adjusted criterion",
        )
        for adjustment in self.criterion_adjustments:
            removed = set(adjustment.removed_premise_ids)
            if not removed <= quarantined:
                raise ValueError(
                    f"{adjustment.criterion} adjustment removes premises that "
                    "were not quarantined"
                )
            criterion = criteria[adjustment.criterion]
            if removed & set(criterion.premise_ids):
                raise ValueError(
                    f"{adjustment.criterion} still cites a removed premise"
                )
            if removed & kept_ids:
                raise ValueError(
                    f"{adjustment.criterion} adjustment removes a kept premise"
                )
            if criterion.status != adjustment.status_after:
                raise ValueError(
                    f"{adjustment.criterion} status does not match its adjustment"
                )
            lowered = adjustment.status_before != adjustment.status_after
            if lowered and criterion.premise_ids:
                raise ValueError(
                    f"{adjustment.criterion} was lowered although premises remain"
                )

    @property
    def quarantined_premise_count(self) -> int:
        return len(self.premise_quarantine)

    @property
    def counted_premises(self) -> tuple[Premise, ...]:
        return tuple(premise for premise in self.premises if premise.counted)

    def assessment(self) -> dict[str, Any]:
        """Return the assessment block; every derived value comes from Python."""

        composition = self.composition
        date = self.analysis_date
        cutoff = self.model_knowledge_cutoff
        per_premise = []
        for premise in self.premises:
            expired = calendar_expired(premise, date)
            per_premise.append(
                {
                    "premise_id": premise.premise_id,
                    "status_as_written": status_as_written(premise, composition, date),
                    "status_today": status_today(premise, date, cutoff),
                    "relation": relation_to_today(premise, composition, date, cutoff),
                    "calendar_expired": expired,
                    "condition": premise_condition(premise, composition, date),
                }
            )
        by_id = {item["premise_id"]: item for item in per_premise}
        counted = self.counted_premises
        written = combine_statuses(
            tuple(by_id[p.premise_id]["status_as_written"] for p in counted)
        )
        remaining = [p for p in counted if not by_id[p.premise_id]["calendar_expired"]]
        today_reason: str | None = None
        if counted and not remaining:
            plausible_today = "not_assessable"
            today_reason = TODAY_REASON_ALL_EXPIRED
        else:
            plausible_today = combine_statuses(
                tuple(by_id[p.premise_id]["status_today"] for p in remaining)
            )
        speculative = speculative_flag(self.premises, composition, date)
        different = different_as_written(self.premises)
        statuses = {
            "different": different,
            "essential": self.essential.status,
            "human": self.human.status,
            "causal": self.causal.status,
            "plausible": written,
        }
        verdict, consistency, violations = verdict_as_written(statuses)
        if self.status != "complete":
            # A failed or partial record has no premises to judge, so the
            # statuses above are vacuous; never present them as a verdict.
            verdict = "indeterminate"
        # Only counted premises affect a derived status, so only they explain it.
        counted_ids = {premise.premise_id for premise in counted}
        conditions = [
            item["condition"]
            for item in per_premise
            if item["condition"] and item["premise_id"] in counted_ids
        ]
        return {
            "plausible_as_written": written,
            "plausible_today": plausible_today,
            "different_as_written": different,
            "condition": "; ".join(conditions) if conditions else None,
            "per_premise": per_premise,
            "essential_as_written": self.essential.to_dict(),
            "causal_as_written": self.causal.to_dict(),
            "human": self.human.to_dict(),
            "comparison_with_existing": self._comparison(statuses),
            "today_reason": today_reason,
            "speculative_premises": speculative,
            "category": profile_category(written, plausible_today, speculative["has"]),
            "verdict_as_written": verdict,
            "consistency": {"status": consistency, "violations": violations},
        }

    def _comparison(self, statuses: Mapping[str, str]) -> list[dict[str, str]]:
        """Where this record's five statuses differ from the existing record's."""

        return [
            {
                "criterion_id": criterion_id,
                "temporal": statuses[criterion_id],
                "existing": self.existing_statuses[criterion_id],
            }
            for criterion_id in models.HEINLEIN_CRITERION_IDS
            if criterion_id in self.existing_statuses
            and self.existing_statuses[criterion_id] != statuses[criterion_id]
        ]

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "analysis_id": self.analysis_id,
            "story_hash": self.story_hash,
            "evidence_set_id": self.evidence_set_id,
            "provenance": self.provenance.to_dict(),
            "status": self.status,
            "failures": [failure.to_dict() for failure in self.failures],
            "analysis_date": self.analysis_date,
            "model_knowledge_cutoff": self.model_knowledge_cutoff,
            "composition": self.composition.to_dict(),
            "premises": [premise.to_dict() for premise in self.premises],
            "existing_statuses": dict(self.existing_statuses),
            "assessment": self.assessment(),
        }
        if self.fact_audit:
            data["fact_audit"] = [audit.to_dict() for audit in self.fact_audit]
        if self.premise_quarantine:
            data["premise_quarantine"] = [
                item.to_dict() for item in self.premise_quarantine
            ]
        if self.criterion_adjustments:
            data["criterion_adjustments"] = [
                item.to_dict() for item in self.criterion_adjustments
            ]
        return data


# --- parsing ------------------------------------------------------------


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _sequence(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list")
    return value


def _unexpected(data: Mapping[str, Any], allowed: set[str], name: str) -> None:
    extra = set(data) - allowed
    if extra:
        raise ValueError(f"{name} has unexpected keys: {sorted(extra)!r}")


def _period_from_dict(data: Any) -> StandingPeriod:
    data = _mapping(data, "standing period")
    _unexpected(
        data,
        {"from", "to", "standing", "basis", "source", "evidence_kind", "note"},
        "standing period",
    )
    # A saved period is read as stored: the source check of WI-SF-0138 runs
    # only on new model answers (``_tool_period``), so a v1 record keeps its
    # stored standings and still matches its stored assessment.
    return StandingPeriod(
        standing=data.get("standing"),
        basis=data.get("basis", "model_asserted"),
        from_date=data.get("from"),
        to_date=data.get("to"),
        source=data.get("source", ""),
        evidence_kind=data.get("evidence_kind"),
        note=data.get("note", ""),
    )


def _premise_from_dict(data: Any) -> Premise:
    data = _mapping(data, "premise")
    _unexpected(
        data,
        {
            "premise_id",
            "kind",
            "claim",
            "anchor",
            "materiality",
            "novel_at_composition",
            "dated_prediction",
            "timeline",
        },
        "premise",
    )
    anchor = _mapping(data.get("anchor"), "anchor")
    prediction = data.get("dated_prediction")
    return Premise(
        premise_id=data.get("premise_id"),
        kind=data.get("kind", "ordinary"),
        claim=data.get("claim"),
        anchor=_anchor_from_dict(anchor),
        materiality=data.get("materiality"),
        novel_at_composition=data.get("novel_at_composition"),
        dated_prediction=(
            None
            if prediction is None
            else DatedPrediction(
                date=_mapping(prediction, "dated_prediction").get("date"),
                claim=prediction.get("claim"),
            )
        ),
        timeline=tuple(
            _period_from_dict(item)
            for item in _sequence(data.get("timeline"), "timeline")
        ),
    )


def _composition_from_dict(data: Any) -> CompositionInterval:
    data = _mapping(data, "composition")
    _unexpected(
        data, {"earliest", "latest", "sources", "override", "caveats"}, "composition"
    )
    sources = []
    for item in _sequence(data.get("sources", []), "sources"):
        item = _mapping(item, "composition source")
        sources.append(
            CompositionSource(
                kind=item.get("kind"),
                value=item.get("value"),
                basis=item.get("basis"),
                hard_bound=item.get("hard_bound", False),
                confidence=item.get("confidence"),
            )
        )
    return CompositionInterval(
        earliest=data.get("earliest"),
        latest=data.get("latest"),
        sources=tuple(sources),
        override=data.get("override", False),
        caveats=tuple(_sequence(data.get("caveats", []), "caveats")),
    )


def _fact_audit_from_dict(data: Any) -> FactAudit:
    data = _mapping(data, "fact audit")
    _unexpected(
        data, {"premise_id", "fact_id", "outcome", "method", "reasons"}, "fact audit"
    )
    return FactAudit(
        premise_id=data.get("premise_id"),
        fact_id=data.get("fact_id"),
        outcome=data.get("outcome"),
        method=data.get("method"),
        reasons=tuple(_sequence(data.get("reasons", []), "reasons")),
    )


def analysis_from_dict(data: Mapping[str, Any]) -> HeinleinTemporalAnalysis:
    """Rebuild an analysis from its serialized form, validating every input.

    Only the model-asserted inputs are read; the derived ``assessment`` values
    are recomputed, so a caller can compare them with the stored ones.
    """

    data = _mapping(data, "analysis")
    _unexpected(
        data,
        {
            "analysis_id",
            "story_hash",
            "evidence_set_id",
            "provenance",
            "status",
            "failures",
            "analysis_date",
            "model_knowledge_cutoff",
            "composition",
            "premises",
            "existing_statuses",
            "assessment",
            "fact_audit",
            "premise_quarantine",
            "criterion_adjustments",
        },
        "analysis",
    )
    assessment = _mapping(data.get("assessment"), "assessment")
    essential = _mapping(assessment.get("essential_as_written"), "essential_as_written")
    causal = _mapping(assessment.get("causal_as_written"), "causal_as_written")
    human = _mapping(assessment.get("human"), "human")
    try:
        provenance = models.ProvenanceRecord(
            **dict(_mapping(data.get("provenance"), "provenance"))
        )
        failures = tuple(
            models.FailureRecord(**dict(_mapping(item, "failure")))
            for item in _sequence(data.get("failures", []), "failures")
        )
    except TypeError as error:
        raise ValueError(str(error)) from error
    return HeinleinTemporalAnalysis(
        analysis_id=data.get("analysis_id"),
        story_hash=data.get("story_hash"),
        evidence_set_id=data.get("evidence_set_id"),
        provenance=provenance,
        analysis_date=data.get("analysis_date"),
        model_knowledge_cutoff=data.get("model_knowledge_cutoff"),
        composition=_composition_from_dict(data.get("composition")),
        premises=tuple(
            _premise_from_dict(item)
            for item in _sequence(data.get("premises"), "premises")
        ),
        essential=CriterionAssessment(
            status=essential.get("status"),
            premise_ids=tuple(
                _sequence(essential.get("premise_ids", []), "premise_ids")
            ),
            rationale=essential.get("rationale", ""),
        ),
        causal=CriterionAssessment(
            status=causal.get("status"),
            premise_ids=tuple(_sequence(causal.get("premise_ids", []), "premise_ids")),
            rationale=causal.get("rationale", ""),
        ),
        human=BorrowedHuman(
            status=human.get("status"),
            source_heinlein_analysis_id=human.get("source_heinlein_analysis_id"),
        ),
        existing_statuses=_mapping(
            data.get("existing_statuses", {}), "existing_statuses"
        ),
        status=data.get("status"),
        failures=failures,
        fact_audit=tuple(
            _fact_audit_from_dict(item)
            for item in _sequence(data.get("fact_audit", []), "fact_audit")
        ),
        premise_quarantine=tuple(
            _quarantined_from_dict(item)
            for item in _sequence(
                data.get("premise_quarantine", []), "premise_quarantine"
            )
        ),
        criterion_adjustments=tuple(
            _adjustment_from_dict(item)
            for item in _sequence(
                data.get("criterion_adjustments", []), "criterion_adjustments"
            )
        ),
    )


def _anchor_from_dict(anchor: Mapping[str, Any]) -> PremiseAnchor:
    _unexpected(anchor, {"offset", "quote", "match_notes"}, "anchor")
    return PremiseAnchor(
        offset=anchor.get("offset"),
        quote=anchor.get("quote"),
        match_notes=tuple(_sequence(anchor.get("match_notes", []), "match_notes")),
    )


def _quarantined_from_dict(data: Any) -> QuarantinedPremise:
    data = _mapping(data, "quarantined premise")
    _unexpected(data, {"reason", "premise"}, "quarantined premise")
    _require_keys(data, {"reason", "premise"}, "quarantined premise")
    return QuarantinedPremise(reason=data.get("reason"), premise=data.get("premise"))


def _adjustment_from_dict(data: Any) -> CriterionAdjustment:
    data = _mapping(data, "criterion adjustment")
    keys = {
        "criterion",
        "removed_premise_ids",
        "status_before",
        "status_after",
        "reason",
    }
    _unexpected(data, keys, "criterion adjustment")
    _require_keys(data, keys, "criterion adjustment")
    return CriterionAdjustment(
        criterion=data.get("criterion"),
        removed_premise_ids=tuple(
            _sequence(data.get("removed_premise_ids"), "removed_premise_ids")
        ),
        status_before=data.get("status_before"),
        status_after=data.get("status_after"),
        reason=data.get("reason"),
    )


# --- building a record from a stage response (WI-SF-0127) ----------------

# The stage asks the model only for facts: premises with standing timelines and
# the author-frame ``essential`` and ``causal`` statuses. The model never
# returns a derived value (status over an interval, relation, flag, category or
# verdict) and never states a basis: every fact and date it names is recorded
# as ``model_asserted`` so a later fact table can audit it.
_TOOL_PREMISE_KEYS = {
    "premise_id",
    "kind",
    "claim",
    "paragraph_id",
    "quote",
    "materiality",
    "novel_at_composition",
    "dated_prediction",
    "timeline",
}
_TOOL_PERIOD_KEYS = {"from", "to", "standing", "evidence_kind", "source"}
_TOOL_CRITERION_KEYS = {"status", "premise_ids", "rationale"}
_TOOL_RESULT_KEYS = {"premises", "essential", "causal"}


def borrow_human(
    source: models.HeinleinAnalysis | None,
    *,
    story_hash: str,
    evidence_set_id: str,
) -> tuple[BorrowedHuman, dict[str, str]]:
    """Copy ``human`` from the selected Heinlein analysis (R8, Open Question 5).

    The source must be complete and match both ``story_hash`` and
    ``evidence_set_id``. A missing, failed or mismatched source gives
    ``not_computed`` and no comparison statuses, never a stage failure. Also
    returns the source's five statuses so the live run can compare them.
    """

    if (
        source is None
        or source.status != "complete"
        or source.story_hash != story_hash
        or source.evidence_set_id != evidence_set_id
    ):
        return BorrowedHuman(), {}
    statuses = {item.criterion_id: item.status for item in source.criteria}
    if "human" not in statuses:
        return BorrowedHuman(), {}
    return (
        BorrowedHuman(
            status=statuses["human"], source_heinlein_analysis_id=source.analysis_id
        ),
        statuses,
    )


def failed_analysis(
    *,
    analysis_id: str,
    story_hash: str,
    evidence_set_id: str,
    provenance: models.ProvenanceRecord,
    analysis_date: str,
    model_knowledge_cutoff: str | None,
    failure: models.FailureRecord,
    composition: CompositionInterval | None = None,
) -> HeinleinTemporalAnalysis:
    """Build a failed record without affecting any other detector.

    The run's validated ``composition`` is kept so a failed record still shows
    which date inputs the run was given.
    """

    unfinished = CriterionAssessment(
        "not_assessable", (), "Heinlein temporal adjudication did not complete."
    )
    return HeinleinTemporalAnalysis(
        analysis_id=analysis_id,
        story_hash=story_hash,
        evidence_set_id=evidence_set_id,
        provenance=provenance,
        analysis_date=analysis_date,
        model_knowledge_cutoff=model_knowledge_cutoff,
        composition=composition or CompositionInterval(),
        premises=(),
        essential=unfinished,
        causal=unfinished,
        status="failed",
        failures=(failure,),
    )


def _require_keys(data: Mapping[str, Any], keys: set[str], name: str) -> None:
    """Every key is required; an explicit null is allowed, an omission is not.

    The runner's JSON fallback does not enforce the tool schema, so an omitted
    ``from``/``to`` must not quietly become an open bound (a fact supported for
    all time) and an omitted ``dated_prediction`` must not become "no prediction".
    """

    missing = keys - set(data)
    if missing:
        raise ValueError(f"{name} is missing keys: {sorted(missing)!r}")


# Notes recorded on a period stored as ``no_evidence`` (WI-SF-0138). The
# model's own standing, when it gave another, is kept in the note.
NOTE_SOURCE_IS_STORY = "the source is the story itself, not real-world evidence"
NOTE_SOURCE_IS_AUTHOR = (
    "the source is the author's invention or speculation, not real-world evidence"
)
NOTE_NO_SOURCE_KNOWN = "no real-world source is known"
NOTE_SOURCE_TEXT_NAMES_STORY = (
    "the source names the story, a fiction or the author's invention, "
    "not real-world evidence"
)
NOTE_MODEL_NO_EVIDENCE = "the model reported no real-world evidence for this period"
NOTE_MODEL_GAVE = "; the model gave {standing!r}"

_KIND_NOTES = {
    EVIDENCE_KIND_STORY: NOTE_SOURCE_IS_STORY,
    EVIDENCE_KIND_AUTHOR_INVENTION: NOTE_SOURCE_IS_AUTHOR,
    EVIDENCE_KIND_NONE_KNOWN: NOTE_NO_SOURCE_KNOWN,
}
# A ``real_world`` source whose text still names the story or the author's
# invention, as in the WI-SF-0131 results ("story", "story text", "Fictional
# narrative", "Andersen's story, 1845", "Author's creation", "Author's
# speculation, 1953-07"). The match is anchored at the start of the source, so
# a real source that merely contains such a word ("New York Times news story on
# Sputnik", "Astounding Science Fiction, March 1944") is not caught; the
# structured ``evidence_kind`` is the primary signal and this is a backstop. A
# converted period keeps the ``evidence_kind`` and source the model gave, and
# its note says the text check converted it.
_STORY_SOURCE_TEXT = re.compile(
    r"(?:the\s+|this\s+|[\w.]+(?:'s|\u2019s)\s+)?"
    r"(?:stor(?:y|ies)|tales?|fiction|fictional\s+narrative|narrative)(?![-\w])"
    r"|(?:the\s+)?author(?:'s|\u2019s|s'|s\u2019|s)?\s+(?:own\s+)?"
    r"(?:creation|invention|speculation|imagination)\b"
    r"|fictional\b",
    re.IGNORECASE,
)


def source_names_story(source: str) -> bool:
    """True when a source begins by naming the story or the author's invention."""

    return _STORY_SOURCE_TEXT.match(source.strip()) is not None


def _no_evidence_note(standing: str, evidence_kind: str, source: str) -> str | None:
    """Why a new period must be stored as ``no_evidence``, or None if it need not be."""

    note = _KIND_NOTES.get(evidence_kind)
    if note is None and source_names_story(source):
        note = NOTE_SOURCE_TEXT_NAMES_STORY
    if note is None:
        return NOTE_MODEL_NO_EVIDENCE if standing == NO_EVIDENCE else None
    if standing != NO_EVIDENCE:
        note += NOTE_MODEL_GAVE.format(standing=standing)
    return note


def _tool_period(data: Any) -> StandingPeriod:
    """Build a period from a new model answer and check its source (WI-SF-0138).

    A period whose source is the story, the author's invention or nothing
    known is stored as ``no_evidence`` with a note, whatever standing the model
    gave it. Saved records are never re-checked (see ``_period_from_dict``).
    """

    data = _mapping(data, "standing period")
    _unexpected(data, _TOOL_PERIOD_KEYS, "standing period")
    _require_keys(data, _TOOL_PERIOD_KEYS, "standing period")
    source = data.get("source")
    _require_non_empty_string(source, "standing period source")
    standing = data.get("standing")
    evidence_kind = data.get("evidence_kind")
    _require_choice(standing, STANDINGS, "standing")
    _require_choice(evidence_kind, EVIDENCE_KINDS, "evidence_kind")
    note = _no_evidence_note(standing, evidence_kind, source)
    return StandingPeriod(
        standing=standing if note is None else NO_EVIDENCE,
        basis="model_asserted",
        from_date=data.get("from"),
        to_date=data.get("to"),
        source=source,
        evidence_kind=evidence_kind,
        note=note or "",
    )


# Match notes, recorded on a premise anchor whenever the quote or paragraph ID
# was not an exact copy. These are the only variations accepted (owner decision,
# 2026-12-15): spacing, one pair of wrapping quotation marks, and digit padding.
NOTE_SPACING = "matched ignoring differences in spaces and line breaks"
NOTE_WRAPPING_QUOTES = "removed one pair of quotation marks around the quote"
NOTE_PADDED_PARAGRAPH = "read paragraph_id {given!r} as {padded!r}"

REASON_UNKNOWN_PARAGRAPH = "paragraph_id is not a paragraph of the story"
REASON_ELLIPSIS = "quote is shortened with an ellipsis and is not in the paragraph"
REASON_NOT_IN_PARAGRAPH = "quote is not in the cited paragraph"
REASON_DUPLICATE_ID = "premise_id repeats an earlier premise"

_WRAPPING_QUOTES = (('"', '"'), ("'", "'"), ("\u201c", "\u201d"), ("\u2018", "\u2019"))
_SHORT_PARAGRAPH_ID = re.compile(r"p(\d{1,4})", re.ASCII)
_ELLIPSES = ("...", ". . .", "\u2026")
# Only spaces, tabs and line breaks count as spacing; no other whitespace.
_SPACING = " \t\r\n"
_SPACING_RUN = re.compile(r"[ \t\r\n]+")


class PremiseRejected(ValueError):
    """One premise cannot be used; the rest of the response still can."""


def _resolve_paragraph(
    paragraph_id: Any, paragraphs: Mapping[str, Any]
) -> tuple[Any, str | None]:
    """Find the cited paragraph, reading ``p3`` as ``p00003`` only if it exists."""

    if not isinstance(paragraph_id, str):
        raise PremiseRejected(REASON_UNKNOWN_PARAGRAPH)
    paragraph = paragraphs.get(paragraph_id)
    if paragraph is not None:
        return paragraph, None
    match = _SHORT_PARAGRAPH_ID.fullmatch(paragraph_id)
    if match is not None:
        padded = f"p{int(match.group(1)):05d}"
        if padded != paragraph_id and padded in paragraphs:
            note = NOTE_PADDED_PARAGRAPH.format(given=paragraph_id, padded=padded)
            return paragraphs[padded], note
    raise PremiseRejected(REASON_UNKNOWN_PARAGRAPH)


def _find_spacing_only(text: str, quote: str) -> tuple[int, int] | None:
    """Find ``quote`` treating any run of spaces and line breaks as equal.

    Nothing else is relaxed: case, quotation marks and dashes must match.
    """

    words = [word for word in _SPACING_RUN.split(quote) if word]
    if not words:
        return None
    pattern = _SPACING_RUN.pattern.join(re.escape(word) for word in words)
    match = re.search(pattern, text)
    return None if match is None else (match.start(), match.end())


def _strip_wrapping_quotes(quote: str) -> str | None:
    stripped = quote.strip(_SPACING)
    for opening, closing in _WRAPPING_QUOTES:
        if (
            len(stripped) > len(opening) + len(closing)
            and stripped.startswith(opening)
            and stripped.endswith(closing)
        ):
            inner = stripped[len(opening) : -len(closing)]
            return inner if inner.strip() else None
    return None


def locate_premise_quote(text: str, quote: str) -> tuple[int, int, tuple[str, ...]]:
    """Locate a premise quote inside one paragraph's text (WI-SF-0137).

    Tries, in order: an exact match; a spacing-only match; and both again after
    removing one pair of quotation marks wrapped around the quote. Returns the
    span in ``text`` and the match notes. A quote shortened with an ellipsis or
    found only in another paragraph is not accepted.
    """

    position = text.find(quote)
    if position >= 0:
        return position, position + len(quote), ()
    span = _find_spacing_only(text, quote)
    if span is not None:
        return span[0], span[1], (NOTE_SPACING,)
    inner = _strip_wrapping_quotes(quote)
    if inner is not None:
        position = text.find(inner)
        if position >= 0:
            # Spacing outside the quotation marks was dropped too; say so.
            notes = (NOTE_WRAPPING_QUOTES,)
            if quote != quote.strip(_SPACING):
                notes += (NOTE_SPACING,)
            return position, position + len(inner), notes
        span = _find_spacing_only(text, inner)
        if span is not None:
            return span[0], span[1], (NOTE_WRAPPING_QUOTES, NOTE_SPACING)
    if any(mark in quote for mark in _ELLIPSES):
        raise PremiseRejected(REASON_ELLIPSIS)
    raise PremiseRejected(REASON_NOT_IN_PARAGRAPH)


def _tool_premise(data: Any, paragraphs: Mapping[str, Any]) -> Premise:
    """Build one premise; any problem with it raises ``PremiseRejected``."""

    try:
        data = _mapping(data, "premise")
        _unexpected(data, _TOOL_PREMISE_KEYS, "premise")
        _require_keys(data, _TOOL_PREMISE_KEYS, "premise")
        paragraph, paragraph_note = _resolve_paragraph(
            data.get("paragraph_id"), paragraphs
        )
        quote = data.get("quote")
        _require_non_empty_string(quote, "premise quote")
        start, end, quote_notes = locate_premise_quote(paragraph.text, quote)
        notes = ((paragraph_note,) if paragraph_note else ()) + quote_notes
        prediction = data.get("dated_prediction")
        if prediction is not None:
            prediction = _mapping(prediction, "dated_prediction")
            _unexpected(prediction, {"date", "claim"}, "dated_prediction")
            _require_keys(prediction, {"date", "claim"}, "dated_prediction")
            prediction = DatedPrediction(
                date=prediction.get("date"), claim=prediction.get("claim")
            )
        return Premise(
            premise_id=data.get("premise_id"),
            kind=data.get("kind"),
            claim=data.get("claim"),
            # The stored quote is the paragraph's own text, so offset and quote
            # always agree with the story; the notes say how it was matched.
            anchor=PremiseAnchor(
                offset=paragraph.start_char + start,
                quote=paragraph.text[start:end],
                match_notes=notes,
            ),
            materiality=data.get("materiality"),
            novel_at_composition=data.get("novel_at_composition"),
            dated_prediction=prediction,
            timeline=tuple(
                _tool_period(item)
                for item in _sequence(data.get("timeline"), "timeline")
            ),
        )
    except PremiseRejected:
        raise
    except TypeError as error:
        # A value of the wrong JSON type, such as a list where a string is
        # required, is still a problem with this premise alone.
        raise PremiseRejected(
            f"premise has a value of the wrong type ({error})"
        ) from error
    except ValueError as error:
        raise PremiseRejected(str(error)) from error


def _tool_premises(
    items: list[Any], paragraphs: Mapping[str, Any]
) -> tuple[tuple[Premise, ...], tuple[QuarantinedPremise, ...]]:
    """Keep the usable premises and set each unusable one aside by itself."""

    kept: list[Premise] = []
    quarantined: list[QuarantinedPremise] = []
    seen: set[str] = set()
    for item in items:
        try:
            premise = _tool_premise(item, paragraphs)
        except PremiseRejected as error:
            quarantined.append(QuarantinedPremise(reason=str(error), premise=item))
            continue
        if premise.premise_id in seen:
            quarantined.append(
                QuarantinedPremise(reason=REASON_DUPLICATE_ID, premise=item)
            )
            continue
        seen.add(premise.premise_id)
        kept.append(premise)
    return tuple(kept), tuple(quarantined)


def _adjust_criterion(
    criterion: CriterionAssessment,
    name: str,
    kept_ids: set[str],
    quarantined_ids: set[str],
) -> tuple[CriterionAssessment, CriterionAdjustment | None]:
    """Drop references to quarantined premises; never raise a status.

    A reference to an ID that was never returned at all is left in place, so
    the record still rejects an invented premise_id as before.
    """

    removed = tuple(
        premise_id
        for premise_id in criterion.premise_ids
        if premise_id in quarantined_ids and premise_id not in kept_ids
    )
    if not removed:
        return criterion, None
    remaining = tuple(
        premise_id for premise_id in criterion.premise_ids if premise_id not in removed
    )
    status = criterion.status
    reason = "removed references to quarantined premises"
    if status == "present" and not remaining:
        status = "ambiguous"
        reason = (
            "every premise this present criterion cited was quarantined, "
            "so it is recorded as ambiguous"
        )
    adjusted = CriterionAssessment(
        status=status, premise_ids=remaining, rationale=criterion.rationale
    )
    return adjusted, CriterionAdjustment(
        criterion=name,
        removed_premise_ids=removed,
        status_before=criterion.status,
        status_after=status,
        reason=reason,
    )


def _tool_criterion(data: Any, name: str) -> CriterionAssessment:
    data = _mapping(data, name)
    _unexpected(data, _TOOL_CRITERION_KEYS, name)
    _require_keys(data, _TOOL_CRITERION_KEYS, name)
    return CriterionAssessment(
        status=data.get("status"),
        premise_ids=tuple(_sequence(data.get("premise_ids"), f"{name} premise_ids")),
        rationale=data.get("rationale"),
    )


def build_analysis(
    *,
    analysis_id: str,
    story_hash: str,
    evidence_set_id: str,
    provenance: models.ProvenanceRecord,
    analysis_date: str,
    model_knowledge_cutoff: str | None,
    composition: CompositionInterval,
    human: BorrowedHuman,
    existing_statuses: Mapping[str, str],
    tool_result: Any,
    paragraphs: Any,
) -> HeinleinTemporalAnalysis:
    """Validate a stage response and build the record (unknown keys are rejected).

    ``paragraphs`` are the prepared story paragraphs (``paragraph_id``,
    ``start_char``, ``text``). A premise anchor is the paragraph start plus the
    position of the quoted text inside it, so a quote that is not in the cited
    paragraph is never given a made-up offset.

    Since WI-SF-0137 a premise that cannot be used (its quote is not in the
    cited paragraph, its paragraph is unknown, or its keys or values are wrong)
    is quarantined by itself and the other premises are kept. References to it
    are removed from ``essential`` and ``causal``, and a ``present`` criterion
    left with no premise becomes ``ambiguous``; both are recorded. A response
    that is malformed as a whole still raises ``ValueError``.
    """

    result = _mapping(tool_result, "tool_result")
    _unexpected(result, _TOOL_RESULT_KEYS, "tool_result")
    _require_keys(result, _TOOL_RESULT_KEYS, "tool_result")
    by_id = {paragraph.paragraph_id: paragraph for paragraph in paragraphs}
    premises, quarantined = _tool_premises(
        _sequence(result.get("premises"), "premises"), by_id
    )
    kept_ids = {premise.premise_id for premise in premises}
    quarantined_ids = {
        item.premise_id for item in quarantined if item.premise_id is not None
    }
    adjustments = []
    criteria = {}
    for name in ("essential", "causal"):
        criterion, adjustment = _adjust_criterion(
            _tool_criterion(result.get(name), name), name, kept_ids, quarantined_ids
        )
        criteria[name] = criterion
        if adjustment is not None:
            adjustments.append(adjustment)
    return HeinleinTemporalAnalysis(
        analysis_id=analysis_id,
        story_hash=story_hash,
        evidence_set_id=evidence_set_id,
        provenance=provenance,
        analysis_date=analysis_date,
        model_knowledge_cutoff=model_knowledge_cutoff,
        composition=composition,
        premises=premises,
        essential=criteria["essential"],
        causal=criteria["causal"],
        human=human,
        existing_statuses=existing_statuses,
        premise_quarantine=quarantined,
        criterion_adjustments=tuple(adjustments),
    )
