"""Tests for the bounded Worldcon Knight/Novum spike runner."""

from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import tempfile
import types
import unittest
from unittest.mock import patch

from experimental.science_fiction_analysis_trial import run_worldcon_spike
from lcats.analysis.science_fiction import composition_sources
from lcats.analysis.science_fiction import fact_table
from lcats.analysis.science_fiction import heinlein_temporal
from lcats.analysis.science_fiction import preparation
from lcats.analysis.science_fiction import knight
from lcats.analysis.science_fiction import models
from lcats.analysis.science_fiction import novum
from lcats.analysis.science_fiction import rendering
from lcats.analysis.science_fiction import sidecar
from lcats.llm import backend as llm_backend
from lcats.llm import openai_backend
from lcats.utils import compat
from lcats.utils import checkpoint


class _MalformedToolBackend:
    def complete(self, **_kwargs):
        return llm_backend.BackendResponse(
            text="",
            tool_result="not an object",
            model="malformed-tool",
            input_tokens=11,
            output_tokens=7,
        )


class _MalformedNestedBackend:
    def complete(self, **kwargs):
        payload = json.loads(kwargs["messages"][-1]["content"])
        result = run_worldcon_spike._fake_tool_result(payload)
        result["knight_criteria"].append("not a criterion object")
        result["novum_candidates"].append("not a candidate object")
        result["novum_candidates"][0]["novelty"] = "present but malformed"
        result["novum_candidates"][0]["reader_facing_evidence_ids"] = "evidence-1"
        return llm_backend.BackendResponse(
            text="",
            tool_result=result,
            model="malformed-nested",
            input_tokens=13,
            output_tokens=17,
        )


class _SuvinFailureBackend:
    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()

    def complete(self, **kwargs):
        if kwargs["tool"]["name"] == run_worldcon_spike.SUVIN_TOOL_NAME:
            return llm_backend.BackendResponse(
                text="",
                tool_result="malformed Suvin result",
                model="suvin-failure",
                input_tokens=19,
                output_tokens=5,
            )
        return self.delegate.complete(**kwargs)


class _KnightUsageFailureBackend:
    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()

    def complete(self, **kwargs):
        if kwargs["tool"]["name"] == run_worldcon_spike.KNIGHT_TOOL_NAME:
            error = RuntimeError("Knight provider failure")
            error.input_tokens = 7
            error.output_tokens = 9
            error.raw_content = "partial Knight response"
            raise error
        return self.delegate.complete(**kwargs)


class _NoToolCallJsonBackend:
    def complete(self, **kwargs):
        payload = json.loads(kwargs["messages"][-1]["content"])
        result = run_worldcon_spike._fake_stage_result(payload, kwargs["tool"])
        raise llm_backend.NoToolCallError(
            "local runtime returned JSON content without a tool call",
            input_tokens=23,
            output_tokens=31,
            raw_content=json.dumps(result),
        )


class _MalformedNoToolCallJsonBackend:
    def complete(self, **_kwargs):
        raise llm_backend.NoToolCallError(
            "local runtime returned malformed JSON content",
            input_tokens=2,
            output_tokens=3,
            raw_content="{malformed",
        )


class _EmptyNoToolCallBackend:
    def complete(self, **_kwargs):
        raise llm_backend.NoToolCallError(
            "local runtime returned no tool call or content",
            input_tokens=4,
            output_tokens=5,
            raw_content="",
        )


class _BackendErrorBackend:
    def complete(self, **_kwargs):
        error = RuntimeError("provider disconnected")
        error.input_tokens = 29
        error.output_tokens = 0
        error.raw_content = "partial provider content"
        raise error


class _FailOnceBackend:
    def __init__(self, failure: Exception, target_tool: str):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.failure = failure
        self.target_tool = target_tool
        self.calls = []
        self.responses = []

    def complete(self, **kwargs):
        tool_name = kwargs["tool"]["name"]
        self.calls.append((tool_name, kwargs["max_tokens"]))
        if (
            tool_name == self.target_tool
            and sum(1 for name, _ in self.calls if name == tool_name) == 1
        ):
            raise self.failure
        response = self.delegate.complete(**kwargs)
        self.responses.append(response)
        return response


class _AlwaysTruncatedBackend:
    def __init__(self, target_tool: str):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.target_tool = target_tool
        self.calls = []

    def complete(self, **kwargs):
        tool_name = kwargs["tool"]["name"]
        self.calls.append((tool_name, kwargs["max_tokens"]))
        if tool_name == self.target_tool:
            raise llm_backend.TruncatedResponseError(
                "truncated",
                stop_reason="max_tokens",
                max_tokens=kwargs["max_tokens"],
                input_tokens=5,
                output_tokens=7,
                raw_content="partial",
            )
        return self.delegate.complete(**kwargs)


class _UnexpectedBackend:
    def __init__(self):
        self.calls = 0

    def complete(self, **_kwargs):
        self.calls += 1
        raise AssertionError("backend should not be called for a reused checkpoint")


class _UnknownEvidenceBackend:
    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()

    def complete(self, **kwargs):
        response = self.delegate.complete(**kwargs)
        result = copy.deepcopy(response.tool_result)
        tool_name = kwargs["tool"]["name"]
        if tool_name == run_worldcon_spike.KNIGHT_TOOL_NAME:
            result["knight_criteria"][0]["supporting_evidence_ids"].append(
                "ev-unknown-runner"
            )
        elif tool_name == run_worldcon_spike.HEINLEIN_TOOL_NAME:
            result["heinlein_criteria"][0]["counterevidence_ids"].append(
                "ev-unknown-runner"
            )
        elif tool_name == run_worldcon_spike.SUVIN_TOOL_NAME:
            result["novum_candidates"][0]["novelty"]["supporting_evidence_ids"].append(
                "ev-unknown-runner"
            )
        response.tool_result = result
        return response


class _ValidationConnectionBackend:
    def __init__(self):
        self.calls = 0

    def complete(self, **_kwargs):
        self.calls += 1
        raise ValueError("invalid structured output: connection field is malformed")


class WorldconSpikeRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.manifest_path = run_worldcon_spike.DEFAULT_MANIFEST

    def tearDown(self):
        self.tmp.cleanup()

    def _manifest_with_gate(self, mode: str, **updates) -> pathlib.Path:
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        data["gates"][mode].update(updates)
        manifest_path = self.root / f"{mode}-manifest.json"
        manifest_path.write_text(json.dumps(data), encoding="utf-8")
        return manifest_path

    def test_dry_run_reports_smoke_plan_without_outputs(self):
        output_root = self.root / "dry"

        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=output_root,
                dry_run=True,
            )
        )

        self.assertEqual("dry_run", summary["status"])
        self.assertEqual("smoke", summary["mode"])
        self.assertEqual(3, summary["plan"]["story_count"])
        self.assertEqual([], summary["stories"])
        self.assertFalse((output_root / "worldcon_spike_summary.json").exists())

    def test_paid_canary_writes_approval_snapshot_and_decision(self):
        output_root = self.root / "paid-canary"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=run_worldcon_spike.DeterministicSpikeBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    mode=run_worldcon_spike.CANARY_MODE,
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-8",
                    approve_paid=True,
                )
            )

        snapshot = json.loads(
            (output_root / "approval_snapshot.json").read_text(encoding="utf-8")
        )
        self.assertEqual("pending", snapshot["decision"])
        self.assertEqual(5.0, snapshot["budget_usd"])
        self.assertEqual(5.0, snapshot["cumulative_budget_usd"])
        self.assertEqual(146, snapshot["source_manifest"]["story_count"])
        self.assertIn("schema_sha256", snapshot["configuration"])
        self.assertEqual("proceed", summary["decision"])

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=run_worldcon_spike.DeterministicSpikeBackend(),
        ):
            with self.assertRaisesRegex(ValueError, "does not match"):
                run_worldcon_spike.run_spike(
                    run_worldcon_spike.RunnerOptions(
                        manifest_path=self.manifest_path,
                        output_root=output_root,
                        mode=run_worldcon_spike.CANARY_MODE,
                        backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                        model="claude-opus-4-8",
                        approve_paid=True,
                        prior_spend_usd=1.0,
                    )
                )

    def test_paid_gate_rejects_missing_prior_spend_and_bad_source(self):
        sample_manifest = self._manifest_with_gate(
            run_worldcon_spike.SAMPLE_MODE,
            requires_smoke_success=False,
        )
        with self.assertRaisesRegex(ValueError, "prior-spend-usd"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=sample_manifest,
                    output_root=self.root / "missing-prior",
                    mode=run_worldcon_spike.SAMPLE_MODE,
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-8",
                    approve_paid=True,
                )
            )

        bad_data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        bad_data["source_worldcon_manifest_sha256"] = "0" * 64
        bad_manifest = self.root / "bad-source-manifest.json"
        bad_manifest.write_text(json.dumps(bad_data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sha256"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=bad_manifest,
                    output_root=self.root / "bad-source",
                    mode=run_worldcon_spike.CANARY_MODE,
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-8",
                    approve_paid=True,
                )
            )

    def test_budget_stop_preserves_completed_stories_and_records_decision(self):
        manifest_path = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            estimated_cost_usd=3.0,
            estimated_story_cost_usd=2.0,
            cumulative_budget_usd=3.0,
        )
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=manifest_path,
                output_root=self.root / "budget-stop",
            )
        )

        self.assertEqual("budget_stopped", summary["status"])
        self.assertEqual("stop_for_budget", summary["decision"])
        self.assertEqual(1, summary["totals"]["complete"])

    def test_cumulative_budget_stop_uses_prior_stage_spend(self):
        manifest_path = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            estimated_cost_usd=10.0,
            estimated_story_cost_usd=2.0,
            cumulative_budget_usd=10.0,
        )
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=manifest_path,
                output_root=self.root / "cumulative-budget-stop",
                prior_spend_usd=9.0,
            )
        )

        self.assertEqual("budget_stopped", summary["status"])
        self.assertEqual(0, summary["totals"]["complete"])
        self.assertEqual(9.0, summary["totals"]["prior_spend_usd"])

    def test_resume_after_budget_stop_reuses_completed_story(self):
        manifest_path = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            estimated_cost_usd=3.0,
            estimated_story_cost_usd=2.0,
            cumulative_budget_usd=3.0,
        )
        output_root = self.root / "resume-budget-stop"
        first = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=manifest_path,
                output_root=output_root,
            )
        )
        self.assertEqual("budget_stopped", first["status"])
        resumed_backend = _UnexpectedBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=resumed_backend
        ):
            resumed = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=manifest_path,
                    output_root=output_root,
                    resume=True,
                )
            )
        self.assertEqual("budget_stopped", resumed["status"])
        self.assertEqual(1, resumed["totals"]["complete"])
        self.assertEqual(0, resumed_backend.calls)
        self.assertTrue((output_root / "worldcon_spike_story_results.jsonl").exists())

    def test_fake_smoke_publishes_valid_sidecars_and_report(self):
        output_root = self.root / "smoke"

        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=output_root,
            )
        )

        self.assertEqual("complete", summary["status"])
        self.assertEqual(3, len(summary["stories"]))
        self.assertTrue((output_root / "worldcon_spike_report.md").exists())
        self.assertTrue((output_root / "worldcon_spike_summary.json").exists())
        for story in summary["stories"]:
            data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
            self.assertTrue(sidecar.validate_sidecar(data).valid)
            self.assertEqual(story["story_id"], data["lcats_id"])
            self.assertEqual(
                story["run_id"], data["analyses"]["knight"][0]["provenance"]["run_id"]
            )
            self.assertEqual(
                {"definite_count": 3, "possible_count": 3, "total_count": 7},
                story["knight_interval"],
            )
            self.assertEqual(1, story["qualified_novum_count"])

    def test_unknown_ids_are_logged_once_for_fresh_and_resumed_runs(self):
        output_root = self.root / "unknown-id-runs"
        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_UnknownEvidenceBackend(),
        ):
            first = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    include_heinlein=True,
                )
            )

        self.assertEqual("complete", first["status"])
        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_UnexpectedBackend(),
        ):
            resumed = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    include_heinlein=True,
                    resume=True,
                )
            )

        self.assertEqual("complete", resumed["status"])
        events = [
            json.loads(line)
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if json.loads(line)["event"] == "unknown_evidence_id"
        ]
        by_run = {}
        for event in events:
            by_run.setdefault(event["run_id"], []).append(event)
        self.assertEqual(2, len(by_run))
        expected_stages = {
            run_worldcon_spike.KNIGHT_STAGE,
            run_worldcon_spike.SUVIN_STAGE,
            run_worldcon_spike.HEINLEIN_STAGE,
        }
        for run_events in by_run.values():
            self.assertEqual(expected_stages, {event["stage"] for event in run_events})
            self.assertEqual(3, len(run_events))

    def test_sample_requires_successful_smoke_summary(self):
        with self.assertRaisesRegex(ValueError, "smoke-summary"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "sample",
                    mode=run_worldcon_spike.SAMPLE_MODE,
                )
            )

        smoke_summary_path = self.root / "failed-smoke.json"
        smoke_summary_path.write_text(
            json.dumps({"status": "failed"}),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "successful smoke"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "sample",
                    mode=run_worldcon_spike.SAMPLE_MODE,
                    smoke_summary=smoke_summary_path,
                )
            )

    def test_sample_runs_after_smoke_success(self):
        smoke = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=self.root / "smoke",
            )
        )
        smoke_path = self.root / "smoke" / "worldcon_spike_summary.json"
        self.assertEqual("complete", smoke["status"])

        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=self.root / "sample",
                mode=run_worldcon_spike.SAMPLE_MODE,
                smoke_summary=smoke_path,
            )
        )

        self.assertEqual("complete", summary["status"])
        self.assertEqual(10, len(summary["stories"]))

    def test_stage_schemas_are_small_strict_provider_contracts(self):
        schemas = (
            (
                run_worldcon_spike._evidence_tool_schema,
                run_worldcon_spike.EVIDENCE_TOOL_NAME,
                "evidence",
                "evidence_type",
            ),
            (
                run_worldcon_spike._knight_tool_schema,
                run_worldcon_spike.KNIGHT_TOOL_NAME,
                "knight_criteria",
                "criterion_id",
            ),
            (
                run_worldcon_spike._suvin_tool_schema,
                run_worldcon_spike.SUVIN_TOOL_NAME,
                "novum_candidates",
                "cognitive_validation",
            ),
        )
        for schema_factory, tool_name, top_key, nested_key in schemas:
            with self.subTest(tool_name=tool_name):
                schema = schema_factory()
                self.assertEqual(tool_name, schema["name"])
                self.assertTrue(schema["strict"])
                self.assertEqual(
                    {"name", "description", "input_schema", "strict"},
                    set(schema),
                )
                item = schema["input_schema"]["properties"][top_key]["items"]
                self.assertIn(nested_key, item["properties"])
                self.assertFalse(item["additionalProperties"])

    def test_suvin_failure_preserves_evidence_and_knight_partial_success(self):
        output_root = self.root / "partial-success"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_SuvinFailureBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )

        self.assertEqual("complete", summary["status"])
        story = summary["stories"][0]
        self.assertEqual("complete", story["status"])
        self.assertIsNotNone(story["knight_interval"])
        self.assertIsNone(story["qualified_novum_count"])
        sidecar_data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        self.assertTrue(sidecar.validate_sidecar(sidecar_data).valid)
        self.assertEqual(1, len(sidecar_data["evidence_sets"]))
        self.assertEqual("complete", sidecar_data["analyses"]["knight"][0]["status"])
        self.assertEqual("failed", sidecar_data["analyses"]["suvin_novum"][0]["status"])
        self.assertEqual(
            [run_worldcon_spike.SUVIN_RECORD_STAGE],
            [
                item["stage"]
                for item in sidecar_data["partial_success"]["failed_stages"]
            ],
        )
        self.assertIsNone(sidecar_data["current"]["suvin_novum_analysis_id"])
        raw_stage_path = pathlib.Path(story["raw_response_path"]) / (
            f"{run_worldcon_spike.SUVIN_STAGE}.json"
        )
        quarantine_stage_path = (
            output_root
            / "_quarantine"
            / story["run_id"]
            / raw_stage_path.parent.name
            / (f"{run_worldcon_spike.SUVIN_STAGE}.json")
        )
        self.assertTrue(raw_stage_path.exists())
        self.assertTrue(quarantine_stage_path.exists())

    def test_failed_knight_provenance_preserves_backend_usage(self):
        output_root = self.root / "knight-usage-failure"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_KnightUsageFailureBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )

        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        knight = data["analyses"]["knight"][0]
        self.assertEqual("failed", knight["status"])
        self.assertEqual(
            {"input": 7, "output": 9},
            knight["provenance"]["token_usage"],
        )

    def test_evidence_failure_quarantine_references_exact_raw_file(self):
        output_root = self.root / "evidence-quarantine-path"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_MalformedToolBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )

        story = summary["stories"][0]
        raw_path = pathlib.Path(story["raw_response_path"])
        quarantine = pathlib.Path(story["quarantine_path"])
        self.assertTrue(raw_path.is_file())
        self.assertEqual(
            story["raw_response_path"],
            json.loads(quarantine.read_text())["raw_response_path"],
        )

    def test_run_ids_isolate_raw_artifacts_and_jsonl_rows(self):
        output_root = self.root / "reruns"

        first = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=output_root,
                max_stories=1,
            )
        )
        second = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=output_root,
                max_stories=1,
            )
        )

        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertNotEqual(
            first["stories"][0]["raw_response_path"],
            second["stories"][0]["raw_response_path"],
        )
        rows = (
            (output_root / "worldcon_spike_story_results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.assertEqual(2, len(rows))
        self.assertEqual(
            {first["run_id"], second["run_id"]},
            {json.loads(row)["run_id"] for row in rows},
        )

    def test_backend_construction_failure_is_logged_as_run_abort(self):
        output_root = self.root / "backend-construction-failure"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            side_effect=RuntimeError("backend unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "backend unavailable"):
                run_worldcon_spike.run_spike(
                    run_worldcon_spike.RunnerOptions(
                        manifest_path=self.manifest_path,
                        output_root=output_root,
                        max_stories=1,
                    )
                )

        events = [
            json.loads(line)
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual("run_start", events[0]["event"])
        self.assertEqual("run_aborted_unexpected", events[-1]["event"])
        self.assertEqual(events[0]["run_id"], events[-1]["run_id"])

    def test_final_artifact_failure_is_logged_as_run_abort(self):
        output_root = self.root / "final-artifact-failure"

        with patch.object(
            run_worldcon_spike,
            "_write_report",
            side_effect=OSError("report destination unavailable"),
        ):
            with self.assertRaisesRegex(OSError, "report destination unavailable"):
                run_worldcon_spike.run_spike(
                    run_worldcon_spike.RunnerOptions(
                        manifest_path=self.manifest_path,
                        output_root=output_root,
                        max_stories=1,
                    )
                )

        events = [
            json.loads(line)
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual("run_aborted_unexpected", events[-1]["event"])
        self.assertNotIn("run_end", [event["event"] for event in events])

    def test_backend_stage_failure_persists_raw_error_before_quarantine(self):
        output_root = self.root / "backend-stage-failure"
        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_BackendErrorBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )

        story = summary["stories"][0]
        raw_error = pathlib.Path(story["raw_response_path"])
        self.assertTrue(raw_error.exists())
        self.assertEqual(
            "partial provider content",
            json.loads(raw_error.read_text(encoding="utf-8"))["raw_content"],
        )
        quarantine = (
            output_root
            / "_quarantine"
            / story["run_id"]
            / pathlib.Path(story["raw_response_path"]).parent.name
            / "story.json"
        )
        self.assertEqual(
            raw_error.parent.resolve(),
            (output_root / "_raw" / story["run_id"] / raw_error.parent.name).resolve(),
        )
        self.assertTrue(quarantine.exists())

    def test_protected_root_consent_is_forwarded_to_logging_and_pipeline(self):
        output_root = self.root / "forwarding"
        real_run_log = run_worldcon_spike.run_log.RunLog
        real_assembly = run_worldcon_spike.pipeline.run_checkpointed_assembly
        real_publish = run_worldcon_spike.pipeline.publish_sidecar
        with (
            patch.object(
                run_worldcon_spike.run_log,
                "RunLog",
                wraps=real_run_log,
            ) as log_factory,
            patch.object(
                run_worldcon_spike.pipeline,
                "run_checkpointed_assembly",
                wraps=real_assembly,
            ) as assembly,
            patch.object(
                run_worldcon_spike.pipeline,
                "publish_sidecar",
                wraps=real_publish,
            ) as publish,
        ):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    allow_protected_root=True,
                )
            )

        self.assertTrue(log_factory.call_args.kwargs["allow_protected_root"])
        self.assertTrue(assembly.call_args.kwargs["allow_protected_root"])
        self.assertTrue(publish.call_args.kwargs["allow_protected_root"])

    def test_sidecar_provenance_matches_current_code_commit(self):
        output_root = self.root / "commit-match"
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=output_root,
                max_stories=1,
            )
        )
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        self.assertEqual(run_worldcon_spike._git_commit(), summary["code_commit"])
        self.assertEqual(
            summary["code_commit"],
            data["analyses"]["knight"][0]["provenance"]["code_commit"],
        )

    def test_no_tool_call_json_fallback_persists_and_completes(self):
        output_root = self.root / "no-tool-call-json"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_NoToolCallJsonBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )

        self.assertEqual("complete", summary["status"])
        story = summary["stories"][0]
        self.assertEqual("complete", story["status"])
        raw_root = pathlib.Path(story["raw_response_path"])
        self.assertEqual(
            3,
            len(tuple(raw_root.glob("sf_*.json"))),
        )
        evidence_raw = json.loads(
            (raw_root / "sf_evidence.json").read_text(encoding="utf-8")
        )
        self.assertIsInstance(evidence_raw["tool_result"], dict)
        resumed_backend = _UnexpectedBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=resumed_backend
        ):
            resumed = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertEqual("complete", resumed["status"])
        self.assertEqual(0, resumed_backend.calls)
        events = [
            json.loads(line)["event"]
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual(3, events.count("no_tool_call_json_fallback"))

    def test_malformed_no_tool_call_preserves_raw_path_and_usage(self):
        output_root = self.root / "malformed-no-tool-call"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_MalformedNoToolCallJsonBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )

        story = summary["stories"][0]
        self.assertEqual("failed", story["status"])
        self.assertEqual(2, story["input_tokens"])
        self.assertEqual(3, story["output_tokens"])
        raw_path = pathlib.Path(story["raw_response_path"])
        self.assertEqual(
            run_worldcon_spike.EVIDENCE_STAGE,
            raw_path.stem,
        )
        self.assertEqual("{malformed", json.loads(raw_path.read_text())["text"])
        quarantine = pathlib.Path(story["quarantine_path"])
        self.assertEqual(
            story["raw_response_path"],
            json.loads(quarantine.read_text())["raw_response_path"],
        )

    def test_empty_no_tool_call_persists_backend_failure_and_usage(self):
        output_root = self.root / "empty-no-tool-call"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_EmptyNoToolCallBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )

        story = summary["stories"][0]
        self.assertEqual("failed", story["status"])
        self.assertEqual(4, story["input_tokens"])
        self.assertEqual(5, story["output_tokens"])
        raw_path = pathlib.Path(story["raw_response_path"])
        self.assertTrue(raw_path.exists())
        self.assertEqual(
            "NoToolCallError",
            json.loads(raw_path.read_text())["backend_error"],
        )

    def test_stop_on_first_failure_flushes_story_artifacts(self):
        output_root = self.root / "stop-first"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_MalformedToolBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    stop_on_first_failure=True,
                )
            )

        self.assertEqual("failed", summary["status"])
        self.assertEqual(1, len(summary["stories"]))
        story = summary["stories"][0]
        self.assertEqual("failed", story["status"])
        self.assertEqual("ValueError", story["failure_kind"])
        self.assertTrue(pathlib.Path(story["raw_response_path"]).exists())
        self.assertTrue(pathlib.Path(story["quarantine_path"]).exists())
        story_rows = (
            (output_root / "worldcon_spike_story_results.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.assertEqual(1, len(story_rows))
        events = [
            json.loads(line)["event"]
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertIn("story_quarantined", events)
        self.assertIn("run_stopped", events)

    def test_truncation_retries_once_with_higher_limit_and_persists_attempts(self):
        output_root = self.root / "truncation-retry"
        backend = _FailOnceBackend(
            llm_backend.TruncatedResponseError(
                "truncated",
                stop_reason="max_tokens",
                max_tokens=4096,
                input_tokens=5,
                output_tokens=7,
                raw_content="partial",
            ),
            run_worldcon_spike.EVIDENCE_TOOL_NAME,
        )

        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )

        self.assertEqual("complete", summary["status"])
        evidence_calls = [
            max_tokens
            for name, max_tokens in backend.calls
            if name == run_worldcon_spike.EVIDENCE_TOOL_NAME
        ]
        self.assertEqual([4096, 8192], evidence_calls)
        raw_root = pathlib.Path(summary["stories"][0]["raw_response_path"])
        self.assertTrue((raw_root / "sf_evidence-backend-error.json").exists())
        self.assertTrue((raw_root / "sf_evidence-attempt-2.json").exists())

        retry_payload = json.loads(
            (raw_root / "sf_evidence-attempt-2.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            backend.responses[0].input_tokens, retry_payload["input_tokens"]
        )
        self.assertEqual(
            backend.responses[0].output_tokens, retry_payload["output_tokens"]
        )
        self.assertEqual(8192, retry_payload["effective_max_tokens"])

        resumed_backend = _UnexpectedBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=resumed_backend
        ):
            resumed = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertEqual("complete", resumed["status"])
        self.assertEqual(0, resumed_backend.calls)
        self.assertEqual(0, resumed["totals"]["input_tokens"])

    def test_failed_truncation_preserves_effective_retry_limit(self):
        output_root = self.root / "failed-truncation-retry"
        backend = _AlwaysTruncatedBackend(run_worldcon_spike.KNIGHT_TOOL_NAME)

        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )

        self.assertEqual("complete", summary["status"])
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        knight = data["analyses"]["knight"][0]
        self.assertEqual("failed", knight["status"])
        self.assertEqual(
            8192, knight["provenance"]["generation_parameters"]["max_tokens"]
        )
        raw_root = pathlib.Path(story["raw_response_path"])
        failed_payload = json.loads(
            (raw_root / "sf_knight-backend-error-attempt-2.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(8192, failed_payload["effective_max_tokens"])

    def test_transient_failure_retries_once_and_content_filter_does_not(self):
        output_root = self.root / "typed-retries"
        transient = _FailOnceBackend(
            llm_backend.TransientProviderError(
                "temporary provider failure", input_tokens=3, output_tokens=4
            ),
            run_worldcon_spike.EVIDENCE_TOOL_NAME,
        )
        with patch.object(run_worldcon_spike, "_make_backend", return_value=transient):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )
        self.assertEqual("complete", summary["status"])
        self.assertEqual(
            2,
            sum(
                1
                for name, _ in transient.calls
                if name == run_worldcon_spike.EVIDENCE_TOOL_NAME
            ),
        )

        class ContentFilterBackend:
            def __init__(self):
                self.calls = 0

            def complete(self, **_kwargs):
                self.calls += 1
                raise RuntimeError("provider content filter rejected request")

        filtered = ContentFilterBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=filtered):
            failed = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "content-filter",
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )
        self.assertEqual("failed", failed["status"])
        self.assertEqual(1, filtered.calls)

    def test_resume_reuses_matching_model_stage_checkpoints(self):
        output_root = self.root / "resume-stages"
        first_backend = run_worldcon_spike.DeterministicSpikeBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=first_backend
        ):
            first = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertEqual("complete", first["status"])

        second_backend = _UnexpectedBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=second_backend
        ):
            second = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertEqual("complete", second["status"])
        self.assertEqual(0, second_backend.calls)
        self.assertEqual(0, second["totals"]["input_tokens"])
        self.assertEqual(0, second["totals"]["output_tokens"])
        second_data = sidecar.load_json(
            pathlib.Path(second["stories"][0]["sidecar_path"])
        )
        self.assertTrue(
            second_data["analyses"]["knight"][0]["provenance"]["generation_parameters"][
                "reused_from_checkpoint"
            ]
        )
        self.assertTrue(
            pathlib.Path(second["stories"][0]["raw_response_path"]).exists()
        )
        self.assertTrue(
            pathlib.Path(second["stories"][0]["raw_response_path"])
            .joinpath("index.json")
            .exists()
        )

    def test_non_resume_run_persists_model_checkpoints_for_later_resume(self):
        output_root = self.root / "ordinary-checkpoints"
        first_backend = run_worldcon_spike.DeterministicSpikeBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=first_backend
        ):
            first = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )
        self.assertEqual("complete", first["status"])

        second_backend = _UnexpectedBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=second_backend
        ):
            second = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertEqual("complete", second["status"])
        self.assertEqual(0, second_backend.calls)
        events = [
            json.loads(line)["event"]
            for line in (output_root / "worldcon_spike_run_log.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertGreaterEqual(events.count("stage_reused"), 3)

    def test_resume_reuses_package_relative_raw_paths(self):
        package_root = run_worldcon_spike.paths.find_pyproject_root(
            run_worldcon_spike.__file__
        ).resolve()
        with tempfile.TemporaryDirectory(dir=package_root) as temp_dir:
            output_root = pathlib.Path(temp_dir)
            first = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    resume=True,
                )
            )
            self.assertEqual("complete", first["status"])
            second_backend = _UnexpectedBackend()
            with patch.object(
                run_worldcon_spike, "_make_backend", return_value=second_backend
            ):
                second = run_worldcon_spike.run_spike(
                    run_worldcon_spike.RunnerOptions(
                        manifest_path=self.manifest_path,
                        output_root=output_root,
                        max_stories=1,
                        resume=True,
                    )
                )
            self.assertEqual("complete", second["status"])
            self.assertEqual(0, second_backend.calls)

    def test_validation_error_with_transport_word_is_not_retried(self):
        output_root = self.root / "validation-no-retry"
        backend = _ValidationConnectionBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                    stop_on_first_failure=True,
                )
            )
        self.assertEqual("failed", summary["status"])
        self.assertEqual(1, backend.calls)

    def test_provider_status_codes_and_overloaded_errors_are_transient(self):
        for status in (429, 500, 502, 503, 504, 529):
            error = RuntimeError(f"provider failure {status}")
            error.status_code = status
            self.assertEqual(
                "transient", run_worldcon_spike._classify_stage_failure(error)
            )
        http_status_error = RuntimeError("provider failure")
        http_status_error.status_code = None
        http_status_error.http_status = 503
        self.assertEqual(
            "transient",
            run_worldcon_spike._classify_stage_failure(http_status_error),
        )
        self.assertEqual(
            "transient",
            run_worldcon_spike._classify_stage_failure(
                RuntimeError("overloaded_error")
            ),
        )

    def test_checkpoint_response_requires_structured_tool_result(self):
        self.assertFalse(
            run_worldcon_spike._valid_checkpoint_response(
                {
                    "model": "fake",
                    "tool_result": None,
                    "raw_response_path": str(self.root / "raw.json"),
                },
                self.root,
            )
        )

    def test_checkpoint_response_rejects_artifact_outside_output_root(self):
        outside = self.root.parent / "outside-raw.json"
        outside.write_text("{}", encoding="utf-8")
        try:
            self.assertFalse(
                run_worldcon_spike._valid_checkpoint_response(
                    {
                        "model": "fake",
                        "tool_result": {},
                        "raw_response_path": str(outside),
                    },
                    self.root,
                )
            )
        finally:
            outside.unlink()

    def test_truncation_retry_records_effective_token_limit_in_provenance(self):
        output_root = self.root / "truncation-provenance"
        backend = _FailOnceBackend(
            llm_backend.TruncatedResponseError(
                "truncated",
                stop_reason="max_tokens",
                max_tokens=4096,
                input_tokens=5,
                output_tokens=7,
            ),
            run_worldcon_spike.KNIGHT_TOOL_NAME,
        )
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )
        data = sidecar.load_json(pathlib.Path(summary["stories"][0]["sidecar_path"]))
        self.assertEqual(
            8192,
            data["analyses"]["knight"][0]["provenance"]["generation_parameters"][
                "max_tokens"
            ],
        )

    def test_malformed_nested_tool_output_is_quarantined_not_crashing(self):
        output_root = self.root / "malformed-nested"

        with patch.object(
            run_worldcon_spike,
            "_make_backend",
            return_value=_MalformedNestedBackend(),
        ):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=output_root,
                    max_stories=1,
                )
            )

        self.assertEqual("complete", summary["status"])
        self.assertEqual(1, len(summary["stories"]))
        story = summary["stories"][0]
        self.assertEqual("complete", story["status"])
        self.assertTrue(pathlib.Path(story["raw_response_path"]).exists())
        self.assertIsNone(story["quarantine_path"])

    def test_paid_backend_requires_both_manifest_and_cli_approval(self):
        with self.assertRaisesRegex(ValueError, "approve-paid"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "paid",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    dry_run=True,
                )
            )

        with self.assertRaisesRegex(ValueError, "manifest does not authorize"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "paid",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    approve_paid=True,
                    dry_run=True,
                )
            )

    def test_paid_backend_requires_pinned_approval_metadata(self):
        missing_pins = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            paid_model_calls_authorized=True,
            estimated_cost_usd=1.0,
            estimated_wall_clock_minutes=5.0,
        )
        with self.assertRaisesRegex(ValueError, "approved_backend"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=missing_pins,
                    output_root=self.root / "paid-missing-pins",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-1",
                    approve_paid=True,
                    dry_run=True,
                )
            )

        mismatch = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            paid_model_calls_authorized=True,
            estimated_cost_usd=1.0,
            approved_backend=run_worldcon_spike.OPENAI_BACKEND,
            approved_model="gpt-5",
            estimated_wall_clock_minutes=5.0,
        )
        with self.assertRaisesRegex(ValueError, "approved_backend"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=mismatch,
                    output_root=self.root / "paid-mismatch",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-1",
                    approve_paid=True,
                    dry_run=True,
                )
            )

        missing_budget = self._manifest_with_gate(
            run_worldcon_spike.SMOKE_MODE,
            paid_model_calls_authorized=True,
            approved_backend=run_worldcon_spike.ANTHROPIC_BACKEND,
            approved_model="claude-opus-4-1",
            estimated_wall_clock_minutes=5.0,
        )
        with self.assertRaisesRegex(ValueError, "estimated_cost_usd"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=missing_budget,
                    output_root=self.root / "paid-missing-budget",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    model="claude-opus-4-1",
                    approve_paid=True,
                    dry_run=True,
                )
            )

    def test_full_mode_requires_explicit_full_approval(self):
        smoke_path = self.root / "smoke.json"
        smoke_path.write_text(json.dumps({"status": "complete"}), encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "smoke-summary"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "full",
                    mode=run_worldcon_spike.FULL_MODE,
                    approve_full_sample=True,
                    dry_run=True,
                )
            )

        with self.assertRaisesRegex(ValueError, "approve-full-sample"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=self.root / "full",
                    mode=run_worldcon_spike.FULL_MODE,
                    smoke_summary=smoke_path,
                    dry_run=True,
                )
            )

        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=self.manifest_path,
                output_root=self.root / "full",
                mode=run_worldcon_spike.FULL_MODE,
                smoke_summary=smoke_path,
                approve_full_sample=True,
                dry_run=True,
            )
        )
        self.assertEqual(146, summary["plan"]["story_count"])

    def test_contract_canary_manifest_selects_exact_two_stories(self):
        manifest = run_worldcon_spike.load_manifest(
            run_worldcon_spike.pathlib.Path(
                "experimental/science_fiction_analysis_trial/manifests/contract_canary_manifest.json"
            )
        )
        stories = run_worldcon_spike.select_stories(
            manifest, run_worldcon_spike.CANARY_MODE
        )
        self.assertEqual(
            (
                "mass_quantities/a_case_of_sunburn__fontenay",
                "anderson/bell",
            ),
            tuple(story.story_id for story in stories),
        )
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=manifest.manifest_path,
                output_root=self.root / "canary",
                mode=run_worldcon_spike.CANARY_MODE,
                dry_run=True,
            )
        )
        self.assertEqual(2, summary["plan"]["story_count"])
        self.assertEqual(2, summary["plan"]["max_stories"])

    def test_output_root_guard_rejects_protected_roots(self):
        protected = pathlib.Path(__file__).resolve().parents[4] / "corpora"

        with self.assertRaises(checkpoint.ProtectedRootError):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=self.manifest_path,
                    output_root=protected,
                    dry_run=True,
                )
            )


class _HeinleinOverrideBackend:
    """Delegate to the deterministic backend, overriding the Heinlein stage."""

    def __init__(self, override=None):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.override = override
        self.tools = []

    def complete(self, **kwargs):
        name = kwargs["tool"]["name"]
        self.tools.append(name)
        response = self.delegate.complete(**kwargs)
        if name == run_worldcon_spike.HEINLEIN_TOOL_NAME and self.override:
            response.tool_result = self.override(response.tool_result)
        return response


def _heinlein_options(root, **updates):
    return run_worldcon_spike.RunnerOptions(
        manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
        output_root=root,
        max_stories=1,
        include_heinlein=True,
        **updates,
    )


class WorldconSpikeHeinleinStageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, name, backend=None, **updates):
        backend = backend or _HeinleinOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                _heinlein_options(self.root / name, **updates)
            )
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        return summary, story, data, backend

    def test_stage_is_off_by_default_and_leaves_outputs_unchanged(self):
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                output_root=self.root / "off",
                max_stories=1,
            )
        )
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))

        self.assertNotIn("heinlein_verdict", story)
        self.assertNotIn("heinlein_interval", story)
        self.assertNotIn("heinlein_verdicts", summary["totals"])
        self.assertNotIn("include_heinlein", summary["plan"])
        self.assertNotIn("heinlein", data["analyses"])
        self.assertNotIn("heinlein_analysis_id", data["current"])
        self.assertNotIn("heinlein_prompt_version", str(data["current"]))
        report = (self.root / "off" / "worldcon_spike_report.md").read_text("utf-8")
        self.assertNotIn("Heinlein", report)

    def test_enabled_stage_publishes_valid_sidecar_summary_and_report(self):
        summary, story, data, backend = self._run("on")

        self.assertEqual("complete", summary["status"])
        self.assertEqual("qualifies", story["heinlein_verdict"])
        self.assertEqual(
            {"definite_count": 5, "possible_count": 5, "total_count": 5},
            story["heinlein_interval"],
        )
        self.assertEqual(
            {
                "does_not_qualify": 0,
                "indeterminate": 0,
                "qualifies": 1,
                "unavailable": 0,
            },
            summary["totals"]["heinlein_verdicts"],
        )
        self.assertTrue(summary["plan"]["include_heinlein"])
        self.assertTrue(sidecar.validate_sidecar(data).valid)
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("complete", analysis["status"])
        self.assertEqual("qualifies", analysis["verdict"])
        self.assertEqual(
            analysis["analysis_id"], data["current"]["heinlein_analysis_id"]
        )
        self.assertIsNone(data["partial_success"])
        report = (self.root / "on" / "worldcon_spike_report.md").read_text("utf-8")
        self.assertIn("Heinlein verdict: `qualifies`", report)
        self.assertEqual(1, backend.tools.count(run_worldcon_spike.HEINLEIN_TOOL_NAME))
        raw_dir = pathlib.Path(story["raw_response_path"])
        self.assertTrue(
            (raw_dir / f"{run_worldcon_spike.HEINLEIN_STAGE}.json").exists()
        )
        index = json.loads((raw_dir / "index.json").read_text("utf-8"))
        self.assertIn(run_worldcon_spike.HEINLEIN_STAGE, index["stages"])

    def test_dependency_violation_is_quarantined_without_repair(self):
        def violate(result):
            for item in result["heinlein_criteria"]:
                if item["criterion_id"] == "different":
                    item["status"] = "absent"
                    item["supporting_evidence_ids"] = []
            return result

        summary, story, data, _ = self._run(
            "dependency", _HeinleinOverrideBackend(violate)
        )

        self.assertEqual("complete", story["status"])
        self.assertNotIn("heinlein_verdict", story)
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("failed", analysis["status"])
        self.assertIn("cannot be present", analysis["failures"][0]["message"])
        self.assertNotIn("heinlein_analysis_id", data["current"])
        self.assertEqual(
            {"unavailable": 1},
            {k: v for k, v in summary["totals"]["heinlein_verdicts"].items() if v},
        )
        quarantine = (
            self.root
            / "dependency"
            / "_quarantine"
            / story["run_id"]
            / pathlib.Path(story["raw_response_path"]).name
            / f"{run_worldcon_spike.HEINLEIN_STAGE}.json"
        )
        self.assertTrue(quarantine.exists())

    def test_present_without_valid_evidence_is_rejected_not_filled_in(self):
        def strip_support(result):
            for item in result["heinlein_criteria"]:
                item["supporting_evidence_ids"] = ["not-a-real-evidence-id"]
            return result

        _, story, data, _ = self._run(
            "no-evidence", _HeinleinOverrideBackend(strip_support)
        )

        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("failed", analysis["status"])
        self.assertIn("supporting evidence", analysis["failures"][0]["message"])
        self.assertEqual("complete", story["status"])

    def test_missing_criteria_fail_the_heinlein_stage_loudly(self):
        def drop_plausible(result):
            result["heinlein_criteria"] = [
                item
                for item in result["heinlein_criteria"]
                if item["criterion_id"] != "plausible"
            ]
            return result

        _, story, data, _ = self._run(
            "missing", _HeinleinOverrideBackend(drop_plausible)
        )

        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("failed", analysis["status"])
        self.assertIn("missing criteria: plausible", analysis["failures"][0]["message"])
        self.assertEqual("complete", story["status"])
        self.assertEqual("complete", data["analyses"]["knight"][0]["status"])

    def test_heinlein_failure_does_not_affect_knight_or_suvin(self):
        _, story, data, _ = self._run(
            "isolation", _HeinleinOverrideBackend(lambda result: "not an object")
        )

        self.assertEqual("complete", story["status"])
        self.assertEqual("complete", data["analyses"]["knight"][0]["status"])
        self.assertEqual("complete", data["analyses"]["suvin_novum"][0]["status"])
        self.assertEqual("failed", data["analyses"]["heinlein"][0]["status"])
        self.assertEqual(
            [run_worldcon_spike.HEINLEIN_RECORD_STAGE],
            [f["stage"] for f in data["partial_success"]["failed_stages"]],
        )
        self.assertEqual(
            [
                run_worldcon_spike.EVIDENCE_RECORD_STAGE,
                run_worldcon_spike.KNIGHT_RECORD_STAGE,
                run_worldcon_spike.SUVIN_RECORD_STAGE,
            ],
            data["partial_success"]["completed_stages"],
        )
        self.assertIsNotNone(data["current"]["knight_analysis_id"])
        self.assertIsNotNone(data["current"]["suvin_novum_analysis_id"])
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_enabling_heinlein_reuses_existing_knight_and_suvin_checkpoints(self):
        root = self.root / "reuse"
        first = _HeinleinOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=first):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                    output_root=root,
                    max_stories=1,
                    resume=True,
                )
            )
        self.assertNotIn(run_worldcon_spike.HEINLEIN_TOOL_NAME, first.tools)

        second = _HeinleinOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=second):
            summary = run_worldcon_spike.run_spike(_heinlein_options(root, resume=True))

        self.assertEqual("complete", summary["status"])
        self.assertEqual([run_worldcon_spike.HEINLEIN_TOOL_NAME], second.tools)

    def test_heinlein_stage_is_rejected_for_paid_backends(self):
        with self.assertRaisesRegex(ValueError, "Heinlein stage"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                    output_root=self.root / "paid",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    include_heinlein=True,
                    dry_run=True,
                )
            )

    def test_prompt_and_schema_track_the_resolved_rubric(self):
        prompt = run_worldcon_spike._heinlein_system_prompt()
        schema = run_worldcon_spike._heinlein_tool_schema()

        for slot in run_worldcon_spike.rubric_definitions.HEINLEIN_FIVE.text_slots:
            self.assertIn(slot.governing_text, prompt)
        self.assertIn("indispensably affected", prompt)
        self.assertIn("Python derives the result", prompt)
        self.assertEqual(run_worldcon_spike.HEINLEIN_TOOL_NAME, schema["name"])
        criteria = schema["input_schema"]["properties"]["heinlein_criteria"]["items"]
        self.assertEqual(
            list(run_worldcon_spike.models.HEINLEIN_CRITERION_IDS),
            criteria["properties"]["criterion_id"]["enum"],
        )
        self.assertNotIn("verdict", json.dumps(schema))

    def test_stage_payload_does_not_change_knight_or_suvin_prompt_version(self):
        self.assertEqual(
            "worldcon-knight-novum-spike-prompt-v3",
            run_worldcon_spike.PROMPT_VERSION,
        )
        self.assertNotEqual(
            run_worldcon_spike.PROMPT_VERSION,
            run_worldcon_spike.HEINLEIN_PROMPT_VERSION,
        )


HEINLEIN_CANARY_MANIFEST = (
    run_worldcon_spike.DEFAULT_MANIFEST.parent / "heinlein_canary_manifest.json"
)
# Fingerprints recorded before expectations existed; they must never change, or
# approval snapshots that compare them would be invalidated.
RECORDED_MANIFEST_FINGERPRINTS = {
    "contract_canary_manifest.json": (
        "00d68d725355f7b077456eab29278758da18a5dfcfafb0b4287e25745086039e"
    ),
    "worldcon_spike_manifest.json": (
        "582e99655cf896469277ce9fd90b2df29419e1f965e50e90408552ee61b52454"
    ),
}


class _CountingBackend:
    """Delegate to the deterministic backend and record which tools were called."""

    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.tool_names = []

    def complete(self, **kwargs):
        self.tool_names.append(kwargs["tool"]["name"])
        return self.delegate.complete(**kwargs)


class _StageOverrideBackend:
    """Delegate to the deterministic backend, overriding one stage's tool result."""

    def __init__(self, tool_name, override):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.tool_name = tool_name
        self.override = override

    def complete(self, **kwargs):
        response = self.delegate.complete(**kwargs)
        if kwargs["tool"]["name"] == self.tool_name:
            response.tool_result = self.override(response.tool_result)
        return response


class _StageTextBackend:
    """Return text instead of a tool call for one stage, as a local runtime can."""

    def __init__(self, tool_name, text_for):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.tool_name = tool_name
        self.text_for = text_for

    def complete(self, **kwargs):
        if kwargs["tool"]["name"] != self.tool_name:
            return self.delegate.complete(**kwargs)
        payload = json.loads(kwargs["messages"][-1]["content"])
        result = run_worldcon_spike._fake_stage_result(payload, kwargs["tool"])
        raise llm_backend.NoToolCallError(
            "local runtime returned text without a tool call",
            input_tokens=7,
            output_tokens=11,
            raw_content=self.text_for(result),
        )


def _rendered_heinlein_verdict(data):
    """Return the Heinlein verdict word the detailed rendering shows."""

    text = rendering.render_sidecar(data, detail="detailed")
    line = next(item for item in text.splitlines() if "Heinlein Verdict" in item)
    return line.split("**Heinlein Verdict:**", 1)[1].split("(", 1)[0].strip()


def _wrong_heinlein_keys(result):
    """Rename the schema keys the way the WI-SF-0113 canary saw the model do."""

    return {
        "heinlein_criteria": [
            {
                "criterion": item["criterion_id"],
                "decision_state": item["status"],
                "evidence_ids": item["supporting_evidence_ids"],
                "rationale": item["rationale"],
            }
            for item in result["heinlein_criteria"]
        ]
    }


def _all_not_assessable(result):
    return {
        "heinlein_criteria": [
            {
                "criterion_id": item["criterion_id"],
                "status": "not_assessable",
                "supporting_evidence_ids": [],
                "counterevidence_ids": [],
                "rationale": "",
                "confidence": 0.0,
            }
            for item in result["heinlein_criteria"]
        ]
    }


class WorldconStructuredOutputFailLoudTest(unittest.TestCase):
    """WI-SF-0114: mismatched or empty model output fails loudly, not silently."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, name, backend):
        output_root = self.root / name
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(_heinlein_options(output_root))
        story = summary["stories"][0]
        data = (
            sidecar.load_json(pathlib.Path(story["sidecar_path"]))
            if story.get("sidecar_path")
            else None
        )
        return output_root, summary, story, data

    def _events(self, output_root):
        log_path = output_root / "worldcon_spike_run_log.jsonl"
        return [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line
        ]

    def _assert_heinlein_failed_but_story_complete(self, story, data, fragment):
        self.assertEqual("complete", story["status"])
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("failed", analysis["status"])
        self.assertIn(fragment, analysis["failures"][0]["message"])
        self.assertEqual("complete", data["analyses"]["knight"][0]["status"])
        self.assertEqual("complete", data["analyses"]["suvin_novum"][0]["status"])
        return analysis

    def test_wrong_heinlein_keys_are_quarantined_not_defaulted(self):
        _, _, story, data = self._run(
            "wrong-keys",
            _StageOverrideBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME, _wrong_heinlein_keys
            ),
        )

        analysis = self._assert_heinlein_failed_but_story_complete(
            story, data, "criterion_id"
        )
        self.assertEqual("Unavailable", _rendered_heinlein_verdict(data))
        self.assertTrue(
            all(c["status"] == "not_assessable" for c in analysis["criteria"])
        )

    def test_missing_heinlein_criteria_key_is_quarantined(self):
        _, _, story, data = self._run(
            "no-key",
            _StageOverrideBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME,
                lambda result: {"items": result["heinlein_criteria"]},
            ),
        )

        self._assert_heinlein_failed_but_story_complete(
            story, data, "'heinlein_criteria' list"
        )

    def test_missing_required_fields_are_quarantined(self):
        cases = {
            "counterevidence_ids": "counterevidence_ids must be a list of strings",
            "supporting_evidence_ids": (
                "supporting_evidence_ids must be a list of strings"
            ),
            "rationale": "rationale must be a string",
            "confidence": "confidence must be a number",
            "status": "missing or invalid status",
        }
        for field, fragment in cases.items():
            with self.subTest(field=field):

                def drop_field(result, field=field):
                    del result["heinlein_criteria"][0][field]
                    return result

                _, _, story, data = self._run(
                    f"drop-{field}",
                    _StageOverrideBackend(
                        run_worldcon_spike.HEINLEIN_TOOL_NAME, drop_field
                    ),
                )

                self._assert_heinlein_failed_but_story_complete(story, data, fragment)

    def test_an_unhashable_status_gets_the_clear_message(self):
        for name, value in (("list", ["present"]), ("object", {"a": 1})):
            with self.subTest(status=name):

                def set_status(result, value=value):
                    result["heinlein_criteria"][0]["status"] = value
                    return result

                _, _, story, data = self._run(
                    f"status-{name}",
                    _StageOverrideBackend(
                        run_worldcon_spike.HEINLEIN_TOOL_NAME, set_status
                    ),
                )

                analysis = self._assert_heinlein_failed_but_story_complete(
                    story, data, "missing or invalid status"
                )
                self.assertEqual("ValueError", analysis["failures"][0]["kind"])

    def test_unknown_and_duplicate_criteria_are_quarantined(self):
        def unknown(result):
            result["heinlein_criteria"][0]["criterion_id"] = "decision"
            return result

        def duplicate(result):
            result["heinlein_criteria"][1]["criterion_id"] = "different"
            return result

        for name, override, fragment in (
            ("unknown", unknown, "unknown criterion_id"),
            ("duplicate", duplicate, "duplicate criterion"),
        ):
            with self.subTest(name=name):
                _, _, story, data = self._run(
                    name,
                    _StageOverrideBackend(
                        run_worldcon_spike.HEINLEIN_TOOL_NAME, override
                    ),
                )

                self._assert_heinlein_failed_but_story_complete(story, data, fragment)

    def test_wrongly_typed_fields_are_quarantined(self):
        cases = {
            "rationale-null": ("rationale", None, "rationale must be a string"),
            "supporting-string": (
                "supporting_evidence_ids",
                "ev-1",
                "supporting_evidence_ids must be a list of strings",
            ),
            "supporting-member": (
                "supporting_evidence_ids",
                [123],
                "supporting_evidence_ids must be a list of strings",
            ),
            "counter-member": (
                "counterevidence_ids",
                ["ev-1", None],
                "counterevidence_ids must be a list of strings",
            ),
        }
        for name, (field, value, fragment) in cases.items():
            with self.subTest(case=name):

                def retype(result, field=field, value=value):
                    result["heinlein_criteria"][0][field] = value
                    return result

                _, _, story, data = self._run(
                    f"retype-{name}",
                    _StageOverrideBackend(
                        run_worldcon_spike.HEINLEIN_TOOL_NAME, retype
                    ),
                )

                self._assert_heinlein_failed_but_story_complete(story, data, fragment)

    def test_out_of_range_confidence_is_quarantined(self):
        for name, value in (("high", 17), ("negative", -3), ("nan", float("nan"))):
            with self.subTest(name=name):

                def set_confidence(result, value=value):
                    result["heinlein_criteria"][0]["confidence"] = value
                    return result

                _, _, story, data = self._run(
                    f"confidence-{name}",
                    _StageOverrideBackend(
                        run_worldcon_spike.HEINLEIN_TOOL_NAME, set_confidence
                    ),
                )

                self._assert_heinlein_failed_but_story_complete(
                    story, data, "confidence"
                )

    def test_a_valid_mixed_response_is_accepted(self):
        def mixed(result):
            by_id = {item["criterion_id"]: item for item in result["heinlein_criteria"]}
            by_id["causal"]["status"] = "ambiguous"
            by_id["plausible"].update(
                status="not_assessable",
                supporting_evidence_ids=[],
                rationale="",
                confidence=0.0,
            )
            return result

        _, _, story, data = self._run(
            "mixed",
            _StageOverrideBackend(run_worldcon_spike.HEINLEIN_TOOL_NAME, mixed),
        )

        self.assertEqual("complete", story["status"])
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("complete", analysis["status"])
        statuses = {c["criterion_id"]: c["status"] for c in analysis["criteria"]}
        self.assertEqual("present", statuses["different"])
        self.assertEqual("ambiguous", statuses["causal"])
        self.assertEqual("not_assessable", statuses["plausible"])
        self.assertEqual([], analysis["failures"])

    def test_a_genuine_all_not_assessable_response_is_still_accepted(self):
        _, _, story, data = self._run(
            "genuine",
            _StageOverrideBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME, _all_not_assessable
            ),
        )

        self.assertEqual("complete", story["status"])
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("complete", analysis["status"])
        self.assertEqual("indeterminate", analysis["verdict"])
        self.assertEqual([], analysis["failures"])

    def test_one_fenced_json_block_is_unwrapped_and_logged(self):
        output_root, _, story, data = self._run(
            "fenced",
            _StageTextBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME,
                lambda result: "```json\n" + json.dumps(result) + "\n```",
            ),
        )

        self.assertEqual("complete", story["status"])
        self.assertEqual("complete", data["analyses"]["heinlein"][0]["status"])
        events = [(e["event"], e.get("stage")) for e in self._events(output_root)]
        self.assertIn(("no_tool_call_json_fallback", "sf_heinlein"), events)
        self.assertIn(("fenced_json_unwrapped", "sf_heinlein"), events)

    def test_a_fenced_block_with_wrong_keys_is_still_quarantined(self):
        output_root, _, story, data = self._run(
            "fenced-wrong-keys",
            _StageTextBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME,
                lambda result: "```json\n"
                + json.dumps(_wrong_heinlein_keys(result))
                + "\n```",
            ),
        )

        self._assert_heinlein_failed_but_story_complete(story, data, "criterion_id")
        events = [e["event"] for e in self._events(output_root)]
        self.assertIn("fenced_json_unwrapped", events)

    def test_prose_around_the_fence_is_a_failure_that_keeps_its_metadata(self):
        output_root, _, story, data = self._run(
            "prose",
            _StageTextBackend(
                run_worldcon_spike.HEINLEIN_TOOL_NAME,
                lambda result: "Here you go:\n```json\n" + json.dumps(result) + "\n```",
            ),
        )

        self.assertEqual("complete", story["status"])
        analysis = data["analyses"]["heinlein"][0]
        self.assertEqual("failed", analysis["status"])
        self.assertEqual("ValueError", analysis["failures"][0]["kind"])
        quarantine = next((output_root / "_quarantine").rglob("sf_heinlein.json"))
        record = json.loads(quarantine.read_text(encoding="utf-8"))
        self.assertTrue(
            pathlib.Path(record["raw_response_path"]).exists(),
            record["raw_response_path"],
        )
        events = [e["event"] for e in self._events(output_root)]
        self.assertNotIn("fenced_json_unwrapped", events)

    def _evidence_story_failure(self, name, override):
        output_root, summary, story, _ = self._run(
            name,
            _StageOverrideBackend(run_worldcon_spike.EVIDENCE_TOOL_NAME, override),
        )
        self.assertEqual("failed", story["status"])
        self.assertIsNone(story.get("sidecar_path"))
        quarantine = json.loads(
            pathlib.Path(story["quarantine_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual("story", quarantine["stage"])
        return output_root, quarantine

    def test_a_missing_evidence_list_fails_the_story(self):
        _, quarantine = self._evidence_story_failure(
            "no-evidence-key", lambda result: {"items": result["evidence"]}
        )

        self.assertIn("'evidence' list", quarantine["failure_message"])

    def test_all_quarantined_evidence_fails_the_story_with_the_reasons(self):
        def schema_mismatch(result):
            return {
                "evidence": [
                    {
                        "raw_id": item["raw_id"],
                        "quotation": item["quote"],
                        "paraphrase": item["paraphrase"],
                        "confidence": item["confidence"],
                    }
                    for item in result["evidence"]
                ]
            }

        _, quarantine = self._evidence_story_failure("all-quarantined", schema_mismatch)

        self.assertIn("produced no usable evidence", quarantine["failure_message"])
        self.assertIn("evidence_type is required", quarantine["failure_message"])

    def test_an_explicit_empty_evidence_list_is_accepted_with_a_warning(self):
        output_root, _, story, data = self._run(
            "empty-list",
            _StageOverrideBackend(
                run_worldcon_spike.EVIDENCE_TOOL_NAME,
                lambda _result: {"evidence": []},
            ),
        )

        # The evidence stage itself does not fail the story, and the warning is
        # logged. The deterministic backend then cites evidence IDs that do not
        # exist, so the later stages record their own failures; a real model
        # given no evidence would be expected to answer not_assessable.
        self.assertEqual("complete", story["status"])
        self.assertEqual([], data["evidence_sets"][0]["records"])
        events = [
            e for e in self._events(output_root) if e["event"] == "evidence_empty_list"
        ]
        self.assertEqual(1, len(events))
        self.assertEqual("sf_evidence", events[0]["stage"])

    def test_an_old_zero_record_checkpoint_is_not_reused_on_resume(self):
        output_root = self.root / "resume-old-checkpoint"
        counting = _CountingBackend()
        options = lambda: _heinlein_options(output_root, resume=True)  # noqa: E731
        with patch.object(run_worldcon_spike, "_make_backend", return_value=counting):
            first = run_worldcon_spike.run_spike(options())
        self.assertEqual("complete", first["stories"][0]["status"])

        checkpoint_file = next(output_root.glob("*/sf_evidence.json"))
        record = json.loads(checkpoint_file.read_text(encoding="utf-8"))
        # The shape the canary's Vonnegut trials produced: every candidate is
        # quarantined, so an old run would have stored zero usable records.
        record["data"]["tool_result"] = {
            "evidence": [
                {
                    "raw_id": "e1",
                    "quotation": "There were no prisons.",
                    "paragraph_ids": ["p00002"],
                    "paraphrase": "No prisons exist.",
                    "confidence": 0.9,
                }
            ]
        }
        checkpoint_file.write_text(json.dumps(record), encoding="utf-8")
        # Reuse also cross-checks the raw artifact, so rewrite it consistently.
        raw_file = pathlib.Path(record["data"]["raw_response_path"])
        raw = json.loads(raw_file.read_text(encoding="utf-8"))
        raw["tool_result"] = record["data"]["tool_result"]
        raw_file.write_text(json.dumps(raw), encoding="utf-8")

        resumed_backend = _CountingBackend()
        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=resumed_backend
        ):
            second = run_worldcon_spike.run_spike(options())

        self.assertEqual("complete", second["stories"][0]["status"])
        self.assertIn(run_worldcon_spike.EVIDENCE_TOOL_NAME, resumed_backend.tool_names)
        reused = [
            e["stage"]
            for e in self._events(output_root)
            if e["event"] == "stage_reused"
        ]
        self.assertNotIn("sf_evidence", reused)


CANARY_FIXTURES = (
    pathlib.Path(__file__).parent / "fixtures" / "canary_raw_responses.json"
)


TRIAL1_TEMPORAL_FIXTURES = (
    pathlib.Path(__file__).parent
    / "fixtures"
    / "heinlein_temporal_trial1_responses.json"
)

_Q = heinlein_temporal.NOTE_WRAPPING_QUOTES
_S = heinlein_temporal.NOTE_SPACING
_NOT_IN = heinlein_temporal.REASON_NOT_IN_PARAGRAPH
_ELLIPSIS = heinlein_temporal.REASON_ELLIPSIS


def _padded(given, padded):
    return heinlein_temporal.NOTE_PADDED_PARAGRAPH.format(given=given, padded=padded)


# Per story: kept premises with their match notes, quarantined premises with
# their reasons, and criterion adjustments as (removed ids, before, after).
TRIAL1_EXPECTED = {
    "anderson/bell": (
        {},
        {
            "p1": "premise has unexpected keys: ['date']",
            "p2": "premise has unexpected keys: ['date']",
            "p3": "premise has unexpected keys: ['date']",
        },
        {
            "essential": (("p1", "p2", "p3"), "present", "ambiguous"),
            "causal": (("p1", "p2", "p3"), "present", "ambiguous"),
        },
    ),
    "chesterton/blue_cross": (
        {"p1": (_Q, _S), "p2": (_Q, _S), "p3": (_Q, _S), "p4": (_Q,)},
        {"p5": _NOT_IN},
        {"essential": (("p5",), "present", "present")},
    ),
    "london/brown_wolf": ({}, {}, {}),
    "lovecraft/the_call_of_cthulhu": (
        {"p1": (_Q,), "p4": (_Q, _S), "p8": (_Q,)},
        {
            "p2": _NOT_IN,
            "p3": _ELLIPSIS,
            "p5": _NOT_IN,
            "p6": _ELLIPSIS,
            "p7": _ELLIPSIS,
            "p9": _ELLIPSIS,
            "p10": _ELLIPSIS,
        },
        {
            "essential": (("p2", "p3", "p7", "p9", "p10"), "present", "present"),
            "causal": (("p2", "p3", "p7", "p9", "p10"), "present", "present"),
        },
    ),
    "mass_quantities/2_b_r_0_2_b__vonnegut": (
        {
            "p1": (_Q, _S),
            "p2": (_Q,),
            "p3": (_Q, _S),
            "p5": (_Q, _S),
            "p7": (_S,),
            "p8": (_Q, _S),
        },
        {"p4": _NOT_IN, "p6": _NOT_IN},
        {
            "essential": (("p4", "p6"), "present", "present"),
            "causal": (("p4", "p6"), "present", "present"),
        },
    ),
    "mass_quantities/a_bad_day_for_sales__leiber": (
        {"p1": (_S,), "p2": (_S,)},
        {},
        {},
    ),
    "mass_quantities/a_case_of_sunburn__fontenay": (
        {
            "p1": (_padded("p003", "p00003"),),
            "p2": (_padded("p032", "p00032"), _S),
            "p3": (_padded("p063", "p00063"), _S),
            "p4": (_padded("p029", "p00029"), _S),
            "p6": (_padded("p056", "p00056"), _S),
            "p7": (_padded("p016", "p00016"), _S),
            "p8": (_padded("p063", "p00063"), _S),
            "p9": (_padded("p047", "p00047"), _S),
        },
        {"p5": _NOT_IN, "p10": "premise has unexpected keys: ['timeline:']"},
        {
            "essential": (("p5", "p10"), "present", "present"),
            "causal": (("p5", "p10"), "present", "present"),
        },
    ),
    "mass_quantities/he_walked_around_the_horses__piper": (
        {"p1": (_Q, _S), "p2": (_Q, _S)},
        {"p3": _NOT_IN, "p4": _NOT_IN},
        {
            "essential": (("p3",), "present", "present"),
            "causal": (("p3",), "present", "present"),
        },
    ),
    "mass_quantities/the_perfect_tribute__andrews": (
        {"p1": (_Q,)},
        {"p2": _NOT_IN, "p3": _NOT_IN},
        {
            "essential": (("p2",), "present", "present"),
            "causal": (("p2",), "present", "present"),
        },
    ),
}


class HeinleinTemporalTrial1FixtureTest(unittest.TestCase):
    """Replay WI-SF-0131 trial 1's date-aware responses (WI-SF-0137).

    Before WI-SF-0137 eight of these nine responses failed the stage. Each is
    now built, keeping the premises that anchor in their cited paragraph and
    quarantining the rest one by one.
    """

    @classmethod
    def setUpClass(cls):
        data = json.loads(TRIAL1_TEMPORAL_FIXTURES.read_text(encoding="utf-8"))
        cls.responses = data["responses"]
        cls.prepared = {}
        for item in cls.responses:
            story_file = (
                run_worldcon_spike._repo_root() / "corpora" / item["story_path"]
            )
            if not story_file.is_file():
                raise unittest.SkipTest(
                    f"corpus story is not available: {item['story_path']}"
                )
            cls.prepared[item["story_id"]] = preparation.prepare_story_file(story_file)

    @staticmethod
    def _with_evidence_kind(tool_result):
        """Add the v2 ``evidence_kind`` the v1-prompt responses predate.

        WI-SF-0138 made the key required. Marking every period ``real_world``
        keeps this replay about anchoring; the source text check still applies.
        """

        result = copy.deepcopy(tool_result)
        for premise in result.get("premises", []):
            if not isinstance(premise, dict):
                continue
            for period in premise.get("timeline") or []:
                if isinstance(period, dict):
                    period.setdefault("evidence_kind", "real_world")
        return result

    def _build(self, item):
        return heinlein_temporal.build_analysis(
            analysis_id="trial-1",
            story_hash=self.prepared[item["story_id"]].story_hash,
            evidence_set_id="evidence-set",
            provenance=models.ProvenanceRecord(
                run_id="run-trial-1",
                rubric_version=heinlein_temporal.TEMPORAL_RUBRIC_VERSION,
                generated_at="2026-12-14T00:00:00Z",
            ),
            analysis_date="2026-12-14",
            model_knowledge_cutoff=None,
            composition=heinlein_temporal.CompositionInterval(),
            human=heinlein_temporal.BorrowedHuman(),
            existing_statuses={},
            tool_result=self._with_evidence_kind(item["tool_result"]),
            paragraphs=self.prepared[item["story_id"]].paragraphs,
        )

    def test_story_cited_periods_are_stored_as_no_evidence(self):
        # WI-SF-0138: trial 1 cited the story or the author's invention as
        # real-world support. Each such period is now no_evidence with a note,
        # and no kept period cites the story as supported.
        converted = 0
        for item in self.responses:
            for premise in self._build(item).premises:
                for period in premise.timeline:
                    if heinlein_temporal.source_names_story(period.source):
                        self.assertEqual("no_evidence", period.standing)
                        self.assertTrue(period.note)
                        converted += 1
                    else:
                        self.assertNotEqual("no_evidence", period.standing)
        self.assertGreater(converted, 0)

    def test_fixture_covers_all_nine_stories_and_holds_no_paths_or_text(self):
        text = TRIAL1_TEMPORAL_FIXTURES.read_text(encoding="utf-8")

        self.assertNotIn("/Users/", text)
        self.assertEqual(
            set(TRIAL1_EXPECTED), {item["story_id"] for item in self.responses}
        )
        self.assertEqual(
            45, sum(len(item["tool_result"]["premises"]) for item in self.responses)
        )

    def test_each_story_keeps_and_quarantines_the_expected_premises(self):
        for item in self.responses:
            kept, quarantined, adjustments = TRIAL1_EXPECTED[item["story_id"]]
            with self.subTest(story=item["story_id"]):
                analysis = self._build(item)
                self.assertEqual("complete", analysis.status)
                self.assertEqual(
                    kept,
                    {p.premise_id: p.anchor.match_notes for p in analysis.premises},
                )
                self.assertEqual(
                    quarantined,
                    {q.premise_id: q.reason for q in analysis.premise_quarantine},
                )
                self.assertEqual(
                    adjustments,
                    {
                        a.criterion: (
                            a.removed_premise_ids,
                            a.status_before,
                            a.status_after,
                        )
                        for a in analysis.criterion_adjustments
                    },
                )

    def test_every_kept_anchor_is_the_storys_own_text_at_its_offset(self):
        for item in self.responses:
            text = self.prepared[item["story_id"]].normalized_text
            with self.subTest(story=item["story_id"]):
                for premise in self._build(item).premises:
                    anchor = premise.anchor
                    self.assertEqual(
                        anchor.quote,
                        text[anchor.offset : anchor.offset + len(anchor.quote)],
                    )

    def test_totals_match_the_trial_1_classification(self):
        kept = quarantined = 0
        for item in self.responses:
            analysis = self._build(item)
            kept += len(analysis.premises)
            quarantined += analysis.quarantined_premise_count
            # Every built record round-trips through the validating reader.
            rebuilt = heinlein_temporal.analysis_from_dict(analysis.to_dict())
            self.assertEqual(analysis.to_dict(), rebuilt.to_dict())

        self.assertEqual((26, 19), (kept, quarantined))


class WorldconCanaryFixtureTest(unittest.TestCase):
    """Replay the WI-SF-0113 canary's raw responses through the real validators."""

    @classmethod
    def setUpClass(cls):
        data = json.loads(CANARY_FIXTURES.read_text(encoding="utf-8"))
        cls.responses = data["responses"]
        cls.prepared = {}
        for story_path in {item["story_path"] for item in cls.responses}:
            story_file = run_worldcon_spike._repo_root() / "corpora" / story_path
            if not story_file.is_file():
                raise unittest.SkipTest(f"corpus story is not available: {story_path}")
            cls.prepared[story_path] = preparation.prepare_story_file(story_file)

    def _find(self, run, story, stage):
        return next(
            item
            for item in self.responses
            if (item["run"], item["story"], item["stage"]) == (run, story, stage)
        )

    def _evidence_set(self, run, story):
        item = self._find(run, story, "sf_evidence")
        return run_worldcon_spike._build_evidence_set(
            self.prepared[item["story_path"]],
            item["tool_result"],
            backend="openai-compatible",
        )

    def test_fixtures_hold_no_absolute_paths(self):
        text = CANARY_FIXTURES.read_text(encoding="utf-8")

        self.assertNotIn("/Users/", text)

    def test_vonnegut_evidence_from_the_trials_now_fails_the_stage(self):
        for run in ("trial-1", "trial-2", "trial-3"):
            with self.subTest(run=run):
                with self.assertRaises(ValueError) as caught:
                    self._evidence_set(run, "vonnegut")

                message = str(caught.exception)
                self.assertIn("produced no usable evidence", message)
                self.assertIn("evidence_type is required", message)

    def test_vonnegut_baseline_evidence_still_builds(self):
        evidence_set = self._evidence_set("baseline", "vonnegut")

        self.assertEqual(7, len(evidence_set.records))

    def test_bell_evidence_still_builds_in_every_run(self):
        expected = {"baseline": 3, "trial-1": 4, "trial-2": 4, "trial-3": 4}
        for run, count in expected.items():
            with self.subTest(run=run):
                self.assertEqual(count, len(self._evidence_set(run, "bell").records))

    def test_every_canary_heinlein_response_is_rejected_for_its_keys(self):
        bell_evidence = self._evidence_set("trial-2", "bell")
        heinlein = [item for item in self.responses if item["stage"] == "sf_heinlein"]
        self.assertEqual(6, len(heinlein))
        for item in heinlein:
            with self.subTest(run=item["run"], story=item["story"]):
                result = item["tool_result"]
                if result is None:
                    result = compat.extract_json(item["text"], strict_fence=True)
                with self.assertRaises(ValueError) as caught:
                    run_worldcon_spike._heinlein_decisions(result, bell_evidence)

                self.assertIn("criterion_id", str(caught.exception))

    def test_canary_fenced_text_is_unwrapped_by_the_strict_helper(self):
        item = self._find("trial-1", "bell", "sf_heinlein")

        self.assertTrue(item["text"].lstrip().startswith("```json"))
        result = compat.extract_json(item["text"], strict_fence=True)

        self.assertEqual(5, len(result["heinlein_criteria"]))

    def test_unknown_evidence_ids_are_logged_for_every_adjudicator(self):
        prepared = self.prepared[
            self._find("baseline", "vonnegut", "sf_evidence")["story_path"]
        ]
        raw = run_worldcon_spike._fake_tool_result({"text": prepared.normalized_text})
        evidence_set = run_worldcon_spike._build_evidence_set(
            prepared,
            {"evidence": raw["evidence"]},
            backend="openai-compatible",
        )

        class RecordingLog:
            def __init__(self):
                self.events = []

            def event(self, event, **fields):
                self.events.append({"event": event, **fields})

        log = RecordingLog()
        knight_result = {
            "knight_criteria": copy.deepcopy(raw["knight_criteria"]),
        }
        knight_result["knight_criteria"][0]["supporting_evidence_ids"].append(
            "ev-unknown-knight"
        )
        run_worldcon_spike._knight_decisions(
            knight_result,
            evidence_set,
            log=log,
        )

        heinlein_result = {
            "heinlein_criteria": copy.deepcopy(
                run_worldcon_spike._fake_heinlein_criteria()
            ),
        }
        heinlein_result["heinlein_criteria"][0]["counterevidence_ids"].append(
            "ev-unknown-heinlein"
        )
        run_worldcon_spike._heinlein_decisions(
            heinlein_result,
            evidence_set,
            log=log,
        )

        suvin_result = {
            "novum_candidates": copy.deepcopy(raw["novum_candidates"]),
            "dominant_novum_id": raw["dominant_novum_id"],
        }
        candidate = suvin_result["novum_candidates"][0]
        candidate["novelty"]["supporting_evidence_ids"].append("ev-unknown-suvin")
        run_worldcon_spike._novum_candidates(
            suvin_result,
            evidence_set,
            log=log,
        )

        dropped = [
            event for event in log.events if event["event"] == "unknown_evidence_id"
        ]
        self.assertEqual(
            {
                "ev-unknown-knight",
                "ev-unknown-heinlein",
                "ev-unknown-suvin",
            },
            {event["evidence_id"] for event in dropped},
        )
        self.assertEqual(
            {
                run_worldcon_spike.KNIGHT_STAGE,
                run_worldcon_spike.HEINLEIN_STAGE,
                run_worldcon_spike.SUVIN_STAGE,
            },
            {event["stage"] for event in dropped},
        )
        self.assertTrue(all(event["action"] == "dropped" for event in dropped))

    def test_present_decisions_with_only_unknown_ids_still_fail_validation(self):
        prepared = self.prepared[
            self._find("baseline", "vonnegut", "sf_evidence")["story_path"]
        ]
        raw = run_worldcon_spike._fake_tool_result({"text": prepared.normalized_text})
        evidence_set = run_worldcon_spike._build_evidence_set(
            prepared,
            {"evidence": raw["evidence"]},
            backend="openai-compatible",
        )
        knight_result = {"knight_criteria": copy.deepcopy(raw["knight_criteria"])}
        knight_result["knight_criteria"][0]["supporting_evidence_ids"] = [
            "ev-unknown-knight"
        ]
        with self.assertRaisesRegex(ValueError, "supporting evidence"):
            knight.build_analysis(
                analysis_id="unknown-knight",
                story_hash=prepared.story_hash,
                evidence_set=evidence_set,
                decisions=run_worldcon_spike._knight_decisions(
                    knight_result, evidence_set
                ),
                provenance=None,
            )

        suvin_result = {
            "novum_candidates": copy.deepcopy(raw["novum_candidates"]),
            "dominant_novum_id": raw["dominant_novum_id"],
        }
        suvin_result["novum_candidates"][0]["novelty"]["supporting_evidence_ids"] = [
            "ev-unknown-suvin"
        ]
        with self.assertRaisesRegex(ValueError, "supporting evidence"):
            novum.build_analysis(
                analysis_id="unknown-suvin",
                story_hash=prepared.story_hash,
                evidence_set=evidence_set,
                candidates=run_worldcon_spike._novum_candidates(
                    suvin_result, evidence_set
                ),
                provenance=None,
                dominant_novum_id=None,
            )

    def test_unknown_id_logging_does_not_change_stage_fingerprint(self):
        prepared = self.prepared[
            self._find("baseline", "vonnegut", "sf_evidence")["story_path"]
        ]
        evidence_set = self._evidence_set("baseline", "vonnegut")
        options = run_worldcon_spike.RunnerOptions(
            manifest_path=CANARY_FIXTURES,
            output_root=pathlib.Path("fingerprint"),
        )
        fingerprint_args = {
            "stage": run_worldcon_spike.KNIGHT_STAGE,
            "options": options,
            "system_prompt": run_worldcon_spike._knight_system_prompt(),
            "payload": run_worldcon_spike._knight_payload(
                run_worldcon_spike.SpikeStory(
                    story_id="vonnegut",
                    story_path="mass_quantities/2_b_r_0_2_b__vonnegut/story.json",
                    title="Vonnegut",
                    selection_genre="science-fiction",
                ),
                prepared,
                evidence_set,
            ),
            "tool_schema": run_worldcon_spike._knight_tool_schema(),
        }
        before = run_worldcon_spike._model_stage_fingerprint(**fingerprint_args)
        run_worldcon_spike._existing_evidence_ids(
            evidence_set,
            ("ev-unknown-fingerprint",),
            log=types.SimpleNamespace(event=lambda *_args, **_kwargs: None),
            stage=run_worldcon_spike.KNIGHT_STAGE,
            field="knight_criteria[science].supporting_evidence_ids",
        )
        after = run_worldcon_spike._model_stage_fingerprint(**fingerprint_args)
        self.assertEqual(before, after)


class WorldconStructuredOutputPromptTest(unittest.TestCase):
    """The evidence and Heinlein prompts use the tool schema's own key names."""

    @staticmethod
    def _item_keys(tool_schema, array_key):
        item = tool_schema["input_schema"]["properties"][array_key]["items"]
        return list(item["properties"])

    def test_evidence_prompt_names_every_schema_key(self):
        prompt = run_worldcon_spike._evidence_system_prompt()
        keys = self._item_keys(run_worldcon_spike._evidence_tool_schema(), "evidence")

        for key in keys:
            self.assertIn(key, prompt)
        self.assertIn("not quotation", prompt)
        self.assertIn("no Markdown fences", prompt)
        self.assertIn('{"evidence": []}', prompt)

    def test_heinlein_prompt_names_every_schema_key_and_drops_rubric_id(self):
        prompt = run_worldcon_spike._heinlein_system_prompt()
        keys = self._item_keys(
            run_worldcon_spike._heinlein_tool_schema(), "heinlein_criteria"
        )

        for key in keys:
            self.assertIn(key, prompt)
        self.assertIn("not criterion or decision", prompt)
        self.assertNotIn("rubric_id", prompt)
        self.assertNotIn("Decision states", prompt)
        self.assertIn("no Markdown fences", prompt)
        self.assertIn("a status other than present", prompt)

    def test_prompt_examples_are_valid_json_with_the_schema_keys(self):
        cases = (
            (
                run_worldcon_spike._evidence_system_prompt(),
                '{"raw_id"',
                run_worldcon_spike._evidence_tool_schema(),
                "evidence",
            ),
            (
                run_worldcon_spike._heinlein_system_prompt(),
                '{"criterion_id"',
                run_worldcon_spike._heinlein_tool_schema(),
                "heinlein_criteria",
            ),
        )
        for prompt, start, tool_schema, array_key in cases:
            with self.subTest(array_key=array_key):
                example, _ = json.JSONDecoder().raw_decode(
                    prompt[prompt.index(start) :]
                )

                self.assertEqual(
                    sorted(self._item_keys(tool_schema, array_key)), sorted(example)
                )

    def test_prompt_text_changes_the_stage_fingerprints(self):
        options = _heinlein_options(pathlib.Path("unused"))
        payload = {"stage": "x"}

        def fingerprint(prompt):
            return run_worldcon_spike._model_stage_fingerprint(
                stage="sf_heinlein",
                options=options,
                system_prompt=prompt,
                payload=payload,
                tool_schema=run_worldcon_spike._heinlein_tool_schema(),
            )["sha256"]

        current = run_worldcon_spike._heinlein_system_prompt()
        self.assertNotEqual(
            fingerprint(current), fingerprint(current.replace("status", "decision"))
        )

    def test_only_the_heinlein_prompt_version_changed(self):
        self.assertEqual(
            "worldcon-knight-novum-spike-prompt-v3", run_worldcon_spike.PROMPT_VERSION
        )
        self.assertEqual(
            "worldcon-heinlein-spike-prompt-v2",
            run_worldcon_spike.HEINLEIN_PROMPT_VERSION,
        )


class WorldconHeinleinCanaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _manifest_copy(self, name: str, mutate=None) -> pathlib.Path:
        data = json.loads(HEINLEIN_CANARY_MANIFEST.read_text(encoding="utf-8"))
        if mutate is not None:
            mutate(data)
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def _options(self, name, mode, manifest=HEINLEIN_CANARY_MANIFEST, **updates):
        return run_worldcon_spike.RunnerOptions(
            manifest_path=manifest,
            output_root=self.root / name,
            mode=mode,
            include_heinlein=True,
            **updates,
        )

    def test_manifest_has_required_gates_caps_and_no_paid_calls(self):
        manifest = run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)

        self.assertEqual({"smoke", "sample", "canary", "full"}, set(manifest.gates))
        canary = manifest.gates["canary"]
        self.assertEqual(2, canary.max_stories)
        self.assertFalse(canary.paid_model_calls_authorized)
        self.assertEqual(0.0, canary.estimated_cost_usd)
        self.assertEqual(2, len(manifest.canary_stories))
        self.assertGreater(len(manifest.smoke_stories), 0)
        for story in manifest.canary_stories:
            self.assertEqual(
                "operational_check_not_gold_label", story.expectations["kind"]
            )
            self.assertTrue(story.expectations["rationale"])
            self.assertTrue(story.expectations["heinlein_verdict_in"])

    def test_existing_manifest_fingerprints_are_unchanged(self):
        for name, expected in RECORDED_MANIFEST_FINGERPRINTS.items():
            with self.subTest(manifest=name):
                manifest = run_worldcon_spike.load_manifest(
                    run_worldcon_spike.DEFAULT_MANIFEST.parent / name
                )
                self.assertEqual(
                    expected, run_worldcon_spike._manifest_fingerprint(manifest)
                )

    def test_changing_an_expectation_changes_the_fingerprint(self):
        original = run_worldcon_spike._manifest_fingerprint(
            run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)
        )

        def edit(data):
            data["canary_stories"][0]["expectations"]["heinlein_verdict_in"] = [
                "qualifies"
            ]

        changed = run_worldcon_spike._manifest_fingerprint(
            run_worldcon_spike.load_manifest(self._manifest_copy("edited.json", edit))
        )

        self.assertNotEqual(original, changed)

        def drop(data):
            for story in data["canary_stories"]:
                story.pop("expectations")

        dropped = run_worldcon_spike._manifest_fingerprint(
            run_worldcon_spike.load_manifest(self._manifest_copy("dropped.json", drop))
        )
        self.assertNotEqual(original, dropped)

    def test_non_object_expectations_are_rejected(self):
        def bad(data):
            data["canary_stories"][0]["expectations"] = ["not", "an", "object"]

        with self.assertRaisesRegex(ValueError, "expectations must be an object"):
            run_worldcon_spike.load_manifest(self._manifest_copy("bad.json", bad))

    def test_dry_run_plan_shows_the_heinlein_flag_in_smoke_and_canary(self):
        for mode in ("smoke", "canary"):
            with self.subTest(mode=mode):
                summary = run_worldcon_spike.run_spike(
                    self._options(f"dry-{mode}", mode, dry_run=True)
                )
                self.assertTrue(summary["plan"]["include_heinlein"])
                self.assertGreater(summary["plan"]["story_count"], 0)

    def test_fake_smoke_processes_the_manifest_stories_with_heinlein_verdicts(self):
        summary = run_worldcon_spike.run_spike(self._options("smoke", "smoke"))

        self.assertEqual("complete", summary["status"])
        self.assertEqual(2, len(summary["stories"]))
        self.assertEqual(2, summary["totals"]["complete"])
        for story in summary["stories"]:
            self.assertEqual("qualifies", story["heinlein_verdict"])
            data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
            self.assertTrue(sidecar.validate_sidecar(data).valid)
            self.assertEqual("complete", data["analyses"]["heinlein"][0]["status"])

    def test_fake_canary_completes_and_persists_the_manifest_snapshot(self):
        summary = run_worldcon_spike.run_spike(self._options("canary", "canary"))

        self.assertEqual("complete", summary["status"])
        self.assertEqual(2, len(summary["stories"]))
        snapshot = self.root / "canary" / run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME
        self.assertEqual(
            HEINLEIN_CANARY_MANIFEST.read_text(encoding="utf-8"),
            snapshot.read_text(encoding="utf-8"),
        )
        recorded = json.loads(snapshot.read_text(encoding="utf-8"))
        self.assertTrue(
            all(item["expectations"] for item in recorded["canary_stories"])
        )

    def test_dry_run_writes_no_snapshot_or_output(self):
        run_worldcon_spike.run_spike(self._options("dry-quiet", "canary", dry_run=True))

        self.assertFalse((self.root / "dry-quiet").exists())

    def test_snapshot_is_the_text_the_manifest_was_loaded_from(self):
        manifest = run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)

        self.assertEqual(
            HEINLEIN_CANARY_MANIFEST.read_text(encoding="utf-8"), manifest.source_text
        )

    def test_manifest_without_expectations_writes_no_snapshot(self):
        run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                output_root=self.root / "legacy",
                max_stories=1,
            )
        )

        self.assertFalse(
            (
                self.root / "legacy" / run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME
            ).exists()
        )

    def test_resume_refuses_a_manifest_that_dropped_every_expectation(self):
        first = self._manifest_copy("first-keep.json")
        run_worldcon_spike.run_spike(
            self._options("dropped", "canary", manifest=first, resume=True)
        )

        def drop(data):
            for story in data["canary_stories"]:
                story.pop("expectations")

        stripped = self._manifest_copy("stripped.json", drop)
        with self.assertRaisesRegex(ValueError, "manifest_snapshot.json"):
            run_worldcon_spike.run_spike(
                self._options("dropped", "canary", manifest=stripped, resume=True)
            )

    def test_snapshot_is_never_written_through_a_symlink(self):
        manifest = run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)
        outside = self.root / "outside.txt"
        dangling_root = self.root / "dangling"
        dangling_root.mkdir()
        (dangling_root / run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME).symlink_to(
            outside
        )
        existing_root = self.root / "existing"
        existing_root.mkdir()
        victim = self.root / "victim.txt"
        victim.write_text("keep me", encoding="utf-8")
        (existing_root / run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME).symlink_to(
            victim
        )

        for root in (dangling_root, existing_root):
            with self.subTest(root=root.name):
                with self.assertRaisesRegex(ValueError, "must not be a symlink"):
                    run_worldcon_spike._write_manifest_snapshot(root, manifest)

        self.assertFalse(outside.exists())
        self.assertEqual("keep me", victim.read_text(encoding="utf-8"))

    def test_snapshot_write_leaves_no_temporary_files(self):
        manifest = run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)
        root = self.root / "clean"

        run_worldcon_spike._write_manifest_snapshot(root, manifest)

        self.assertEqual(
            [run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME],
            sorted(item.name for item in root.iterdir()),
        )

    def test_resume_refuses_a_manifest_edited_after_the_first_run(self):
        first = self._manifest_copy("first.json")
        run_worldcon_spike.run_spike(
            self._options("resume", "canary", manifest=first, resume=True)
        )

        def edit(data):
            data["canary_stories"][1]["expectations"]["heinlein_verdict_in"] = [
                "qualifies"
            ]

        edited = self._manifest_copy("edited.json", edit)
        with self.assertRaisesRegex(ValueError, "manifest_snapshot.json"):
            run_worldcon_spike.run_spike(
                self._options("resume", "canary", manifest=edited, resume=True)
            )

    def test_only_loopback_endpoints_count_as_no_cost(self):
        manifest = run_worldcon_spike.load_manifest(HEINLEIN_CANARY_MANIFEST)
        gate = manifest.gates["canary"]
        cases = {
            "http://localhost:11434/v1": False,
            "http://LOCALHOST:11434/v1": False,
            "http://127.0.0.1:11434/v1": False,
            "http://127.0.0.2:11434/v1": False,
            "http://[::1]:11434/v1": False,
            "http://[::ffff:127.0.0.1]:11434/v1": False,
            "http://[::ffff:7f00:1]:11434/v1": False,
            "http://[::ffff:8.8.8.8]:11434/v1": True,
            "http://[::ffff:192.168.1.5]:11434/v1": True,
            "http://localhost.:11434/v1": True,
            "http://localhost@evil.example/v1": True,
            "http://127.0.0.1.evil.example/v1": True,
            "https://api.example.com/v1": True,
            "http://192.168.1.20:11434/v1": True,
            "http://localhost.evil.example/v1": True,
            "http://user@evil.example/v1": True,
            "not a url": True,
            "": True,
            None: True,
        }
        for base_url, paid in cases.items():
            with self.subTest(base_url=base_url):
                options = run_worldcon_spike.RunnerOptions(
                    backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                    base_url=base_url,
                )
                self.assertEqual(
                    paid, run_worldcon_spike._paid_call_requested(options, gate)
                )

    def test_heinlein_flag_is_rejected_for_a_remote_compatible_endpoint(self):
        with self.assertRaisesRegex(ValueError, "Heinlein stage"):
            run_worldcon_spike.run_spike(
                self._options(
                    "remote",
                    "canary",
                    backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                    base_url="https://api.example.com/v1",
                    dry_run=True,
                )
            )

    def test_heinlein_flag_is_accepted_for_a_loopback_endpoint(self):
        summary = run_worldcon_spike.run_spike(
            self._options(
                "loopback",
                "canary",
                backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                base_url="http://localhost:11434/v1",
                model="gpt-oss:20b",
                dry_run=True,
            )
        )

        self.assertTrue(summary["plan"]["include_heinlein"])
        self.assertEqual("http://localhost:11434/v1", summary["plan"]["base_url"])


class _SpyBackend:
    """Delegate to the deterministic backend and keep what it was sent."""

    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.systems = []
        self.users = []

    def complete(self, **kwargs):
        self.systems.append(kwargs["system"])
        self.users.append(kwargs["messages"][-1]["content"])
        return self.delegate.complete(**kwargs)


class _OpenAIShapedClient:
    """Stand-in for openai.OpenAI that answers with deterministic tool calls."""

    def __init__(self):
        self.requests = []
        self.chat = types.SimpleNamespace(
            completions=types.SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        name = kwargs["tools"][0]["function"]["name"]
        payload = json.loads(kwargs["messages"][-1]["content"])
        result = run_worldcon_spike._fake_stage_result(payload, {"name": name})
        function = types.SimpleNamespace(arguments=json.dumps(result))
        message = types.SimpleNamespace(
            content=None, tool_calls=[types.SimpleNamespace(function=function)]
        )
        choice = types.SimpleNamespace(message=message, finish_reason="tool_calls")
        usage = types.SimpleNamespace(prompt_tokens=11, completion_tokens=13)
        return types.SimpleNamespace(choices=[choice], usage=usage, model="stub-model")


class _TemporalOverrideBackend:
    """Delegate to the deterministic backend, overriding the date-aware stage."""

    def __init__(self, override=None, raises=False):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.override = override
        self.raises = raises
        self.tools = []

    def complete(self, **kwargs):
        name = kwargs["tool"]["name"]
        self.tools.append(name)
        if name == run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME and self.raises:
            raise RuntimeError("provider content filter rejected request")
        response = self.delegate.complete(**kwargs)
        if name == run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME and self.override:
            response.tool_result = self.override(response.tool_result)
        return response


class _RecordingTemporalBackend(_TemporalOverrideBackend):
    """Record the messages sent to the date-aware stage and to the others."""

    def __init__(self):
        super().__init__()
        self.temporal_messages = []
        self.other_messages = []

    def complete(self, **kwargs):
        if kwargs["tool"]["name"] == run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME:
            self.temporal_messages.append(kwargs["messages"])
        else:
            self.other_messages.append(kwargs["messages"])
        return super().complete(**kwargs)


# WI-SF-0131: three stories whose date-aware input changed between trials 1 and
# 3 only in the evidence-set ID, and whose verdicts all changed (story hashes
# and Heinlein source IDs were the same in both trials).
ID_ONLY_PAIRS = (
    (
        "anderson__bell",
        "efb26f6f0d04d06386773b8c80dcacc20287eae87647ceaf5ee4cf7f8aaae9ea",
        "anderson__bell-heinlein-v1",
        ("sfes-13d3a24a29e8627a", "sfes-145896f9c6e9b6c1"),
    ),
    (
        "mass_quantities__a_bad_day_for_sales__leiber",
        "2b2212329f6bf945ff816a7d5f3f52671bb1e127d23f8271372687ad5b4bd55c",
        "mass_quantities__a_bad_day_for_sales__leiber-heinlein-v1",
        ("sfes-2274bf68d7dca48b", "sfes-d7497577add7be92"),
    ),
    (
        "mass_quantities__the_perfect_tribute__andrews",
        "f16bb0e83b4edfa3f23fc81bc5768ea2f725e2bd0ecc86e20efe48a4b01310ed",
        "mass_quantities__the_perfect_tribute__andrews-heinlein-v1",
        ("sfes-a4f4edc32522b2f1", "sfes-812ff9cad9d78218"),
    ),
)


class HeinleinTemporalMessageTest(unittest.TestCase):
    """The model message leaves out internal IDs; the fingerprint keeps them."""

    @staticmethod
    def _payload(story_id, story_hash, human_source, evidence_set_id):
        paragraph = types.SimpleNamespace(paragraph_id="p00001", text="A story.")
        return run_worldcon_spike._heinlein_temporal_payload(
            types.SimpleNamespace(story_id=story_id),
            types.SimpleNamespace(story_hash=story_hash, paragraphs=(paragraph,)),
            types.SimpleNamespace(evidence_set_id=evidence_set_id),
            heinlein_temporal.BorrowedHuman("present", human_source),
            "2026-12-14",
            None,
            heinlein_temporal.CompositionInterval(earliest="1953", latest="1953"),
        )

    @staticmethod
    def _fingerprint(payload):
        return run_worldcon_spike._model_stage_fingerprint(
            stage=run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE,
            options=_temporal_options(pathlib.Path("unused")),
            system_prompt=run_worldcon_spike._heinlein_temporal_system_prompt(),
            payload=payload,
            tool_schema=run_worldcon_spike._heinlein_temporal_tool_schema(),
        )["sha256"]

    def test_trial_pairs_differing_only_in_ids_send_identical_messages(self):
        for story_id, story_hash, human_source, (first, third) in ID_ONLY_PAIRS:
            with self.subTest(story=story_id):
                before = self._payload(story_id, story_hash, human_source, first)
                after = self._payload(story_id, story_hash, human_source, third)
                message = run_worldcon_spike._heinlein_temporal_message

                self.assertEqual(
                    run_worldcon_spike._stable_json(message(before)).encode(),
                    run_worldcon_spike._stable_json(message(after)).encode(),
                )
                self.assertNotEqual(self._fingerprint(before), self._fingerprint(after))

    def test_every_internal_id_is_dropped_and_still_fingerprinted(self):
        base = ("story", "hash", "heinlein-1", "set-1")
        payload = self._payload(*base)
        message = run_worldcon_spike._heinlein_temporal_message(payload)

        self.assertEqual(
            set(payload) - set(run_worldcon_spike.HEINLEIN_TEMPORAL_INTERNAL_IDS),
            set(message),
        )
        for index in range(len(base)):
            changed = list(base)
            changed[index] = changed[index] + "-other"
            other = self._payload(*changed)
            with self.subTest(changed=index):
                self.assertEqual(
                    message, run_worldcon_spike._heinlein_temporal_message(other)
                )
                self.assertNotEqual(
                    self._fingerprint(payload), self._fingerprint(other)
                )


def _temporal_options(root, **updates):
    updates.setdefault("analysis_date", "2026-11-10")
    return run_worldcon_spike.RunnerOptions(
        manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
        output_root=root,
        max_stories=1,
        include_heinlein_temporal=True,
        **updates,
    )


class WorldconSpikeHeinleinTemporalStageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, name, backend=None, **updates):
        backend = backend or _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                _temporal_options(self.root / name, **updates)
            )
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        return summary, story, data, backend

    def test_stage_is_off_by_default_and_leaves_outputs_unchanged(self):
        summary = run_worldcon_spike.run_spike(
            run_worldcon_spike.RunnerOptions(
                manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                output_root=self.root / "off",
                max_stories=1,
            )
        )
        story = summary["stories"][0]
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))

        self.assertNotIn("heinlein_temporal_category", story)
        self.assertNotIn("heinlein_temporal_verdict", story)
        self.assertNotIn("heinlein_temporal_categories", summary["totals"])
        self.assertNotIn("include_heinlein_temporal", summary["plan"])
        self.assertNotIn("heinlein_temporal", data["analyses"])
        self.assertNotIn("heinlein_temporal_analysis_id", data["current"])
        report = (self.root / "off" / "worldcon_spike_report.md").read_text("utf-8")
        self.assertNotIn("temporal", report)

    def test_enabled_stage_publishes_a_valid_record_summary_and_report(self):
        summary, story, data, backend = self._run("on")

        self.assertEqual("complete", summary["status"])
        self.assertTrue(summary["plan"]["include_heinlein_temporal"])
        self.assertEqual("evergreen", story["heinlein_temporal_category"])
        self.assertEqual(
            1, summary["totals"]["heinlein_temporal_categories"]["evergreen"]
        )
        self.assertTrue(sidecar.validate_sidecar(data).valid)
        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertEqual("2026-11-10", record["analysis_date"])
        self.assertEqual("heinlein-temporal-v2", record["provenance"]["rubric_version"])
        self.assertEqual(
            record["analysis_id"], data["current"]["heinlein_temporal_analysis_id"]
        )
        self.assertIsNone(data["partial_success"])
        self.assertEqual(
            1, backend.tools.count(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME)
        )
        report = (self.root / "on" / "worldcon_spike_report.md").read_text("utf-8")
        self.assertIn("Heinlein temporal category: `evergreen`", report)
        raw_dir = pathlib.Path(story["raw_response_path"])
        self.assertTrue(
            (raw_dir / f"{run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE}.json").exists()
        )
        index = json.loads((raw_dir / "index.json").read_text("utf-8"))
        self.assertIn(run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE, index["stages"])

    def test_every_fact_and_date_is_recorded_as_model_asserted(self):
        _, _, data, _ = self._run("basis")

        record = data["analyses"]["heinlein_temporal"][0]
        bases = {
            p["basis"] for premise in record["premises"] for p in premise["timeline"]
        }
        self.assertEqual({"model_asserted"}, bases)

    def test_human_is_not_computed_without_the_heinlein_stage(self):
        _, _, data, _ = self._run("no-source")

        human = data["analyses"]["heinlein_temporal"][0]["assessment"]["human"]
        self.assertEqual("not_computed", human["status"])
        self.assertIsNone(human["source_heinlein_analysis_id"])
        self.assertNotIn("heinlein", data["analyses"])

    def test_human_is_copied_from_the_same_runs_heinlein_record(self):
        _, _, data, _ = self._run("with-source", include_heinlein=True)

        record = data["analyses"]["heinlein_temporal"][0]
        heinlein = data["analyses"]["heinlein"][0]
        human = record["assessment"]["human"]
        self.assertEqual(heinlein["analysis_id"], human["source_heinlein_analysis_id"])
        expected = next(
            item["status"]
            for item in heinlein["criteria"]
            if item["criterion_id"] == "human"
        )
        self.assertEqual(expected, human["status"])
        self.assertEqual(
            sorted(run_worldcon_spike.models.HEINLEIN_CRITERION_IDS),
            sorted(record["existing_statuses"]),
        )
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_a_failed_heinlein_source_gives_not_computed_without_failing(self):
        backend = _HeinleinOverrideBackend(lambda result: "not an object")
        backend_tools = backend.tools
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                _temporal_options(self.root / "bad-source", include_heinlein=True)
            )
        data = sidecar.load_json(pathlib.Path(summary["stories"][0]["sidecar_path"]))

        self.assertEqual("failed", data["analyses"]["heinlein"][0]["status"])
        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertEqual("not_computed", record["assessment"]["human"]["status"])
        self.assertIn(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, backend_tools)

    def test_the_human_source_is_a_stage_fingerprint_input(self):
        root = self.root / "fingerprint"
        first = _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=first):
            run_worldcon_spike.run_spike(
                _temporal_options(root, include_heinlein=True, resume=True)
            )
        self.assertIn(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, first.tools)

        # Same stage inputs: the checkpoint is reused and no call is made.
        same = _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=same):
            run_worldcon_spike.run_spike(
                _temporal_options(root, include_heinlein=True, resume=True)
            )
        self.assertNotIn(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, same.tools)

        # The borrowed human source is gone, so the stage must run again.
        changed = _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=changed):
            run_worldcon_spike.run_spike(_temporal_options(root, resume=True))
        self.assertIn(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, changed.tools)

    def test_a_malformed_response_is_quarantined_and_isolated(self):
        _, story, data, _ = self._run(
            "malformed", _TemporalOverrideBackend(lambda result: "not an object")
        )

        self.assertEqual("complete", story["status"])
        self.assertEqual("complete", data["analyses"]["knight"][0]["status"])
        self.assertEqual("complete", data["analyses"]["suvin_novum"][0]["status"])
        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("failed", record["status"])
        self.assertEqual("indeterminate", record["assessment"]["verdict_as_written"])
        self.assertEqual(
            [run_worldcon_spike.HEINLEIN_TEMPORAL_RECORD_STAGE],
            [f["stage"] for f in data["partial_success"]["failed_stages"]],
        )
        self.assertNotIn("heinlein_temporal_analysis_id", data["current"])
        self.assertNotIn("heinlein_temporal_category", story)
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_a_model_supplied_derived_value_or_unknown_key_is_rejected(self):
        def add_status(result):
            result["premises"][0]["status_as_written"] = "present"
            return result

        def add_top_level(result):
            result["verdict"] = "qualifies"
            return result

        # A derived value inside one premise sets that premise aside (WI-SF-0137);
        # an unknown key on the response as a whole still fails the stage.
        _, _, data, _ = self._run("derived", _TemporalOverrideBackend(add_status))
        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertEqual([], record["premises"])
        self.assertIn("status_as_written", record["premise_quarantine"][0]["reason"])
        _, _, data, _ = self._run("top", _TemporalOverrideBackend(add_top_level))
        self.assertEqual("failed", data["analyses"]["heinlein_temporal"][0]["status"])

    def test_a_failed_stage_keeps_the_runs_composition_inputs(self):
        _, _, data, _ = self._run(
            "failed-keeps-dates",
            _TemporalOverrideBackend(lambda result: "not an object"),
            composition_earliest="1957",
            composition_latest="1958",
        )

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("failed", record["status"])
        self.assertEqual("1957", record["composition"]["earliest"])
        self.assertEqual("1958", record["composition"]["latest"])
        self.assertEqual("owner_supplied", record["composition"]["sources"][0]["kind"])

    def test_the_fake_quote_is_an_unchanged_substring_of_the_paragraph(self):
        for body in (
            "The\nship left now",
            "The  ship   left now",
            "Single",
            "Tab\tseparated words here",
        ):
            with self.subTest(body=body):
                payload = {"text": f"[p1] {body}\n\n[p2] other"}
                result = run_worldcon_spike._fake_heinlein_temporal_result(payload)
                self.assertIn(result["premises"][0]["quote"], body)

    def test_the_default_analysis_date_is_resolved_once_per_run(self):
        with patch.object(run_worldcon_spike, "_make_backend") as make:
            make.return_value = _TemporalOverrideBackend()
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                    output_root=self.root / "default-date",
                    max_stories=2,
                    include_heinlein_temporal=True,
                )
            )

        dates = set()
        for story in summary["stories"]:
            data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
            dates.add(data["analyses"]["heinlein_temporal"][0]["analysis_date"])
        self.assertEqual(1, len(dates))

    def test_an_unmatched_premise_leaves_the_record_without_a_fact_audit(self):
        _, _, data, _ = self._run("no-audit")

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertNotIn("fact_audit", record)
        self.assertEqual(
            {"model_asserted"},
            {p["basis"] for pr in record["premises"] for p in pr["timeline"]},
        )

    def test_a_premise_matching_the_fact_table_is_audited_and_labelled(self):
        def mars(result):
            premise = result["premises"][0]
            premise["claim"] = "Mars has a thick, breathable atmosphere."
            premise["timeline"] = [
                {
                    "from": None,
                    "to": "1965-07",
                    "standing": "open",
                    "evidence_kind": "real_world",
                    "source": "Before.",
                },
                {
                    "from": "1965-07",
                    "to": None,
                    "standing": "contradicted",
                    "evidence_kind": "real_world",
                    "source": "Mariner 4 flyby.",
                },
            ]
            return result

        _, _, data, _ = self._run("audit", _TemporalOverrideBackend(mars))

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertEqual(
            ["table_confirmed"], [a["outcome"] for a in record["fact_audit"]]
        )
        self.assertEqual("mars_thick_atmosphere", record["fact_audit"][0]["fact_id"])
        bases = [p["basis"] for p in record["premises"][0]["timeline"]]
        self.assertEqual(["model_asserted", "table_confirmed"], bases)
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_a_disagreeing_premise_is_reported_and_the_model_is_not_overridden(self):
        def mars(result):
            premise = result["premises"][0]
            premise["claim"] = "Mars has a thick, breathable atmosphere."
            premise["timeline"] = [
                {
                    "from": None,
                    "to": None,
                    "standing": "supported",
                    "evidence_kind": "real_world",
                    "source": "A claim.",
                }
            ]
            return result

        _, _, plain, _ = self._run("plain", _TemporalOverrideBackend(mars))
        record = plain["analyses"]["heinlein_temporal"][0]

        self.assertEqual(["disagreement"], [a["outcome"] for a in record["fact_audit"]])
        self.assertEqual("supported", record["premises"][0]["timeline"][-1]["standing"])
        self.assertEqual(
            "model_asserted", record["premises"][0]["timeline"][-1]["basis"]
        )
        self.assertEqual("present", record["assessment"]["plausible_today"])
        self.assertTrue(sidecar.validate_sidecar(plain).valid)

    def test_a_quote_not_in_the_cited_paragraph_is_quarantined_by_itself(self):
        def wrong_quote(result):
            result["premises"][0]["quote"] = "words that are not in the story"
            return result

        summary, story, data, _ = self._run(
            "quote", _TemporalOverrideBackend(wrong_quote)
        )

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertTrue(record["analysis_id"].endswith("-heinlein-temporal-v3"))
        self.assertTrue(sidecar.validate_sidecar(data).valid)
        (quarantined,) = record["premise_quarantine"]
        self.assertEqual(
            heinlein_temporal.REASON_NOT_IN_PARAGRAPH, quarantined["reason"]
        )
        self.assertEqual(
            "words that are not in the story", quarantined["premise"]["quote"]
        )
        self.assertEqual(
            {"kept": 0, "quarantined": 1}, story["heinlein_temporal_premises"]
        )
        run_root = self.root / "quote"
        files = list(
            (run_root / "_quarantine").rglob(
                f"{run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE}-premises.json"
            )
        )
        self.assertEqual(1, len(files))
        persisted = json.loads(files[0].read_text("utf-8"))
        self.assertEqual(
            record["premise_quarantine"], persisted["quarantined_premises"]
        )
        log = run_root / "worldcon_spike_run_log.jsonl"
        events = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
        self.assertEqual(
            [1],
            [e["quarantined"] for e in events if e["event"] == "premises_quarantined"],
        )
        report = (run_root / "worldcon_spike_report.md").read_text("utf-8")
        self.assertIn("Heinlein temporal premises: `0` kept, `1` quarantined", report)

    def test_an_unknown_timeline_is_accepted_and_never_a_vacuous_present(self):
        def unknown(result):
            result["premises"][0]["timeline"] = []
            return result

        _, _, data, _ = self._run("unknown", _TemporalOverrideBackend(unknown))

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("complete", record["status"])
        self.assertEqual("ambiguous", record["assessment"]["plausible_as_written"])

    def test_a_raising_backend_fails_only_this_stage_and_writes_request_records(self):
        _, story, data, backend = self._run(
            "raising", _TemporalOverrideBackend(raises=True)
        )

        self.assertEqual("complete", story["status"])
        self.assertEqual("failed", data["analyses"]["heinlein_temporal"][0]["status"])
        self.assertEqual("complete", data["analyses"]["knight"][0]["status"])
        raw_root = pathlib.Path(story["raw_response_path"])
        raw_root = raw_root.parent if raw_root.is_file() else raw_root
        record = json.loads(
            (raw_root / "request-sf_heinlein_temporal.json").read_text("utf-8")
        )
        self.assertEqual(run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE, record["stage"])
        self.assertEqual(
            run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME,
            record["request"]["tool"]["name"],
        )
        self.assertTrue(
            (
                raw_root
                / f"{run_worldcon_spike.HEINLEIN_TEMPORAL_STAGE}-backend-error.json"
            ).exists()
            or list(raw_root.glob("sf_heinlein_temporal-backend-error*.json"))
        )

    def test_enabling_the_stage_reuses_every_existing_stage_checkpoint(self):
        root = self.root / "reuse"
        first = _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=first):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                    output_root=root,
                    max_stories=1,
                    include_heinlein=True,
                    resume=True,
                )
            )
        self.assertNotIn(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, first.tools)

        second = _TemporalOverrideBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=second):
            summary = run_worldcon_spike.run_spike(
                _temporal_options(root, include_heinlein=True, resume=True)
            )

        self.assertEqual("complete", summary["status"])
        self.assertEqual([run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME], second.tools)

    def test_the_stage_is_rejected_for_paid_backends_with_its_own_rule(self):
        with self.assertRaisesRegex(ValueError, "date-aware Heinlein stage"):
            run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=run_worldcon_spike.DEFAULT_MANIFEST,
                    output_root=self.root / "paid",
                    backend_kind=run_worldcon_spike.ANTHROPIC_BACKEND,
                    include_heinlein_temporal=True,
                    dry_run=True,
                )
            )

    def test_prompt_and_schema_state_the_owner_decisions(self):
        prompt = run_worldcon_spike._heinlein_temporal_system_prompt()
        schema = run_worldcon_spike._heinlein_temporal_tool_schema()

        self.assertIn("never itself a difference", prompt)
        self.assertIn("counterfactual_divergence", prompt)
        self.assertIn("MECHANISM", prompt)
        self.assertIn("Python derives all of those", prompt)
        for slot_id in ("essential", "causal"):
            self.assertIn(run_worldcon_spike._heinlein_slot_text(slot_id), prompt)
        self.assertEqual(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME, schema["name"])
        properties = schema["input_schema"]["properties"]
        self.assertEqual({"premises", "essential", "causal"}, set(properties))
        self.assertFalse(schema["input_schema"]["additionalProperties"])
        premise = properties["premises"]["items"]
        self.assertFalse(premise["additionalProperties"])
        self.assertNotIn(
            "basis", premise["properties"]["timeline"]["items"]["properties"]
        )

    def test_prompt_defines_a_premise_and_a_real_world_timeline(self):
        # WI-SF-0138: invented people and events are not premises, and a
        # timeline holds only real-world evidence, else no_evidence.
        prompt = run_worldcon_spike._heinlein_temporal_system_prompt()

        self.assertIn("claims about how\nthe world works", prompt)
        self.assertIn("A character, a plot event or a\ndetail of the setting", prompt)
        self.assertIn("is not a premise and is never novel", prompt)
        self.assertIn(
            "The exception\nis a stipulated departure from the real history", prompt
        )
        self.assertIn("only real-world evidence", prompt)
        self.assertIn("are never evidence for a claim", prompt)
        self.assertIn('"no_evidence"', prompt)
        for kind in heinlein_temporal.EVIDENCE_KINDS:
            self.assertIn(f'"{kind}"', prompt)
        self.assertEqual(
            "worldcon-heinlein-temporal-spike-prompt-v3",
            run_worldcon_spike.HEINLEIN_TEMPORAL_PROMPT_VERSION,
        )
        self.assertEqual(
            "heinlein-temporal-v2", heinlein_temporal.TEMPORAL_RUBRIC_VERSION
        )

    def test_schema_offers_no_evidence_and_requires_an_evidence_kind(self):
        schema = run_worldcon_spike._heinlein_temporal_tool_schema()
        period = schema["input_schema"]["properties"]["premises"]["items"][
            "properties"
        ]["timeline"]["items"]

        self.assertIn("no_evidence", period["properties"]["standing"]["enum"])
        self.assertEqual(
            sorted(heinlein_temporal.EVIDENCE_KINDS),
            period["properties"]["evidence_kind"]["enum"],
        )
        self.assertIn("evidence_kind", period["required"])
        self.assertNotIn("note", period["properties"])

    def test_the_model_is_sent_no_internal_ids(self):
        backend = _RecordingTemporalBackend()
        _, story, data, _ = self._run("message", backend)

        message = json.loads(backend.temporal_messages[0][-1]["content"])
        for key in run_worldcon_spike.HEINLEIN_TEMPORAL_INTERNAL_IDS:
            self.assertNotIn(key, message)
        self.assertIn("text", message)
        self.assertIn("composition", message)
        # Other stages still send their payloads as before.
        self.assertIn("story_id", json.loads(backend.other_messages[0][-1]["content"]))
        self.assertTrue(sidecar.validate_sidecar(data).valid)

    def test_inputs_and_composition_are_recorded(self):
        _, _, data, _ = self._run(
            "inputs",
            model_knowledge_cutoff="2025-06",
            composition_earliest="1957",
            composition_latest="1958-03",
        )

        record = data["analyses"]["heinlein_temporal"][0]
        self.assertEqual("2026-11-10", record["analysis_date"])
        self.assertEqual("2025-06", record["model_knowledge_cutoff"])
        composition = record["composition"]
        self.assertEqual("1957", composition["earliest"])
        self.assertEqual("1958-03", composition["latest"])
        self.assertEqual("owner_supplied", composition["sources"][0]["kind"])

    def test_a_missing_composition_leaves_an_unbounded_interval_with_a_caveat(self):
        _, _, data, _ = self._run("unbounded")

        composition = data["analyses"]["heinlein_temporal"][0]["composition"]
        self.assertIsNone(composition["earliest"])
        self.assertIsNone(composition["latest"])
        self.assertTrue(composition["caveats"])

    def test_invalid_date_inputs_fail_the_run_before_any_model_call(self):
        bad_inputs = (
            {"composition_earliest": "garbage"},
            {"composition_earliest": "1960", "composition_latest": "1950"},
            {"composition_earliest": "2040"},
            {"composition_latest": "2040"},
            {"analysis_date": "notadate"},
            {"model_knowledge_cutoff": "junk"},
        )
        for updates in bad_inputs:
            with self.subTest(**updates):
                backend = _TemporalOverrideBackend()
                with patch.object(
                    run_worldcon_spike, "_make_backend", return_value=backend
                ):
                    with self.assertRaises(ValueError):
                        run_worldcon_spike.run_spike(
                            _temporal_options(self.root / "bad", **updates)
                        )
                self.assertEqual([], backend.tools)

    def test_the_command_line_flags_reach_the_options(self):
        args = run_worldcon_spike._parse_args(
            [
                "--include-heinlein-temporal",
                "--analysis-date",
                "2026-11-10",
                "--model-knowledge-cutoff",
                "2025-06",
                "--composition-earliest",
                "1957",
                "--composition-latest",
                "1958",
            ]
        )
        options = run_worldcon_spike._options_from_args(args)

        self.assertTrue(options.include_heinlein_temporal)
        self.assertEqual("2026-11-10", options.analysis_date)
        self.assertEqual("2025-06", options.model_knowledge_cutoff)
        self.assertEqual(
            ("1957", "1958"), (options.composition_earliest, options.composition_latest)
        )
        self.assertFalse(
            run_worldcon_spike._options_from_args(
                run_worldcon_spike._parse_args([])
            ).include_heinlein_temporal
        )


_EXPERIMENT_DIR = run_worldcon_spike.DEFAULT_MANIFEST.parent.parent
_VALIDATION_MANIFEST = (
    _EXPERIMENT_DIR / "manifests" / "heinlein_temporal_validation_manifest.json"
)
_CONTROL_DATES = _EXPERIMENT_DIR / "heinlein_temporal_control_dates.json"
_VALIDATION_DATES = _EXPERIMENT_DIR / "heinlein_temporal_validation_dates.json"
_OTHER_STAGE_TOOLS = (
    run_worldcon_spike.EVIDENCE_TOOL_NAME,
    run_worldcon_spike.KNIGHT_TOOL_NAME,
    run_worldcon_spike.SUVIN_TOOL_NAME,
    run_worldcon_spike.HEINLEIN_TOOL_NAME,
)


def _default_smoke_ids():
    manifest = run_worldcon_spike.load_manifest(run_worldcon_spike.DEFAULT_MANIFEST)
    return [story.story_id for story in manifest.smoke_stories]


def _write_dates(path, stories):
    path.write_text(
        json.dumps({"version": "lcats-composition-dates-v1", "stories": stories}),
        encoding="utf-8",
    )
    return path


class WorldconCompositionDatesFileTest(unittest.TestCase):
    """--composition-dates-file gives each story its own interval (WI-SF-0134)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.ids = _default_smoke_ids()

    def tearDown(self):
        self.tmp.cleanup()

    def _dates(self, name="dates.json", first_latest="1958-03"):
        return _write_dates(
            self.root / name,
            {
                self.ids[0]: {
                    "earliest": "1957",
                    "latest": first_latest,
                    "basis": "test basis one",
                    "caveats": ["test caveat one"],
                },
                self.ids[1]: {"latest": "1931-06", "basis": "test basis two"},
                "corpus/not_in_this_run": {"latest": "1900", "basis": "unused"},
            },
        )

    def _run(self, name, backend=None, **updates):
        backend = backend or _TemporalOverrideBackend()
        options = {
            "manifest_path": run_worldcon_spike.DEFAULT_MANIFEST,
            "output_root": self.root / name,
            "max_stories": 3,
            "include_heinlein_temporal": True,
            "analysis_date": "2026-11-10",
        }
        options.update(updates)
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(**options)
            )
        return summary, backend

    @staticmethod
    def _composition(story):
        data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
        return data["analyses"]["heinlein_temporal"][0]["composition"]

    def test_each_story_gets_its_own_interval_from_the_file(self):
        self.assertGreaterEqual(len(self.ids), 3)
        summary, _ = self._run("two", composition_dates_file=self._dates())
        stories = {story["story_id"]: story for story in summary["stories"]}

        first = self._composition(stories[self.ids[0]])
        self.assertEqual(("1957", "1958-03"), (first["earliest"], first["latest"]))
        self.assertEqual("owner_supplied", first["sources"][0]["kind"])
        self.assertEqual("test basis one", first["sources"][0]["basis"])
        self.assertIn("test caveat one", first["caveats"])

        second = self._composition(stories[self.ids[1]])
        self.assertEqual((None, "1931-06"), (second["earliest"], second["latest"]))
        self.assertEqual("test basis two", second["sources"][0]["basis"])

    def test_a_story_missing_from_the_file_is_unbounded_and_listed(self):
        summary, _ = self._run("missing", composition_dates_file=self._dates())
        stories = {story["story_id"]: story for story in summary["stories"]}

        third = self._composition(stories[self.ids[2]])
        self.assertEqual((None, None), (third["earliest"], third["latest"]))
        self.assertIn(composition_sources.UNBOUNDED_CAVEAT, third["caveats"])

        plan = summary["plan"]["composition_dates"]
        path = self.root / "dates.json"
        self.assertEqual(run_worldcon_spike._display_path(path), plan["path"])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), plan["sha256"])
        self.assertEqual(self.ids[:2], plan["stories_with_dates"])
        self.assertEqual([self.ids[2]], plan["stories_without_dates"])
        self.assertEqual(["corpus/not_in_this_run"], plan["unknown_story_ids"])

    def test_the_dates_file_is_read_once_per_run(self):
        real_parse = composition_sources.parse_owner_dates
        calls = []

        def counting_parse(text):
            calls.append(text)
            return real_parse(text)

        with patch.object(
            composition_sources, "parse_owner_dates", side_effect=counting_parse
        ):
            self._run("read-once", composition_dates_file=self._dates())
        self.assertEqual(1, len(calls))

    def test_the_plan_has_no_dates_entry_without_the_flag(self):
        summary, _ = self._run("no-flag", max_stories=1)
        self.assertNotIn("composition_dates", summary["plan"])

    def test_bad_files_and_flag_combinations_fail_before_any_model_call(self):
        malformed = self.root / "malformed.json"
        malformed.write_text("{not json", encoding="utf-8")
        wrong_version = _write_dates(self.root / "unused.json", {})
        wrong_version.write_text(
            json.dumps({"version": "other", "stories": {}}), encoding="utf-8"
        )
        future = _write_dates(
            self.root / "future.json",
            {self.ids[0]: {"earliest": "2040", "basis": "after the analysis date"}},
        )
        cases = {
            "malformed": {"composition_dates_file": malformed},
            "wrong_version": {"composition_dates_file": wrong_version},
            "missing_file": {"composition_dates_file": self.root / "absent.json"},
            "after_analysis_date": {"composition_dates_file": future},
            "with_earliest": {
                "composition_dates_file": self._dates(),
                "composition_earliest": "1950",
            },
            "with_latest": {
                "composition_dates_file": self._dates(),
                "composition_latest": "1960",
            },
            "without_the_stage": {
                "composition_dates_file": self._dates(),
                "include_heinlein_temporal": False,
            },
        }
        for name, updates in cases.items():
            with self.subTest(name):
                backend = _TemporalOverrideBackend()
                with self.assertRaises((ValueError, OSError)):
                    self._run(f"bad-{name}", backend, **updates)
                self.assertEqual([], backend.tools)

    def test_a_changed_entry_reruns_only_that_storys_date_aware_stage(self):
        root = "resume"
        options = {"include_heinlein": True, "resume": True, "max_stories": 2}
        first, backend = self._run(
            root, composition_dates_file=self._dates(), **options
        )
        self.assertEqual(
            2, backend.tools.count(run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME)
        )

        _, same = self._run(root, composition_dates_file=self._dates(), **options)
        self.assertEqual([], same.tools)

        changed_file = self._dates("changed.json", first_latest="1958-04")
        _, changed = self._run(root, composition_dates_file=changed_file, **options)
        self.assertEqual(
            [run_worldcon_spike.HEINLEIN_TEMPORAL_TOOL_NAME], changed.tools
        )
        for tool in _OTHER_STAGE_TOOLS:
            self.assertNotIn(tool, changed.tools)

    def test_the_command_line_flag_reaches_the_options(self):
        options = run_worldcon_spike._options_from_args(
            run_worldcon_spike._parse_args(
                ["--include-heinlein-temporal", "--composition-dates-file", "d.json"]
            )
        )
        self.assertEqual(pathlib.Path("d.json"), options.composition_dates_file)
        self.assertIsNone(
            run_worldcon_spike._options_from_args(
                run_worldcon_spike._parse_args([])
            ).composition_dates_file
        )


class WorldconTemporalValidationManifestTest(unittest.TestCase):
    """The nine-story manifest for the date-aware live validation (WI-SF-0134)."""

    EXPECTED_ORDER = [
        "mass_quantities/2_b_r_0_2_b__vonnegut",
        "anderson/bell",
        "chesterton/blue_cross",
        "london/brown_wolf",
        "mass_quantities/a_case_of_sunburn__fontenay",
        "mass_quantities/a_bad_day_for_sales__leiber",
        "lovecraft/the_call_of_cthulhu",
        "mass_quantities/the_perfect_tribute__andrews",
        "mass_quantities/he_walked_around_the_horses__piper",
    ]

    def setUp(self):
        self.manifest = run_worldcon_spike.load_manifest(_VALIDATION_MANIFEST)
        self.stories = {
            story.story_id: story
            for story in run_worldcon_spike.select_stories(
                self.manifest, run_worldcon_spike.CANARY_MODE
            )
        }

    @staticmethod
    def _flat(name):
        text = (_EXPERIMENT_DIR / name).read_text(encoding="utf-8")
        return " ".join(text.split())

    def test_canary_mode_selects_the_nine_stories_in_order(self):
        selected = run_worldcon_spike.select_stories(
            self.manifest, run_worldcon_spike.CANARY_MODE
        )
        self.assertEqual(self.EXPECTED_ORDER, [story.story_id for story in selected])
        self.assertEqual(9, self.manifest.gates["canary"].max_stories)
        self.assertFalse(self.manifest.gates["canary"].paid_model_calls_authorized)
        smoke = [story.story_id for story in self.manifest.smoke_stories]
        self.assertEqual(self.EXPECTED_ORDER[7:], smoke)

    def test_existing_expectations_are_copied_unchanged(self):
        source = run_worldcon_spike.load_manifest(
            _EXPERIMENT_DIR / "manifests" / "heinlein_canary_manifest.json"
        )
        for story in source.canary_stories:
            with self.subTest(story.story_id):
                self.assertEqual(
                    story.expectations, self.stories[story.story_id].expectations
                )

    def test_new_expectations_quote_their_source_notes(self):
        bell = self._flat("heinlein_canary_followup_bell_control.md")
        controls = self._flat("heinlein_temporal_live_validation_controls.md")
        for story_id in self.EXPECTED_ORDER[2:6]:
            with self.subTest(story_id):
                expectations = self.stories[story_id].expectations
                self.assertEqual(
                    "operational_check_not_gold_label", expectations["kind"]
                )
                self.assertIn(expectations["rationale"], bell)
        for story_id in self.EXPECTED_ORDER[7:]:
            with self.subTest(story_id):
                expectations = self.stories[story_id].expectations
                self.assertIn(expectations["rationale"], controls)
        self.assertEqual(
            ["absent"],
            self.stories[self.EXPECTED_ORDER[7]].expectations[
                "heinlein_temporal_different_in"
            ],
        )
        horses = self.stories[self.EXPECTED_ORDER[8]].expectations
        self.assertEqual(["present"], horses["heinlein_temporal_different_in"])
        self.assertEqual(
            ["counterfactual_divergence"],
            horses["heinlein_temporal_counted_premise_kinds_required"],
        )

    def test_the_probe_carries_no_expectation(self):
        self.assertEqual({}, self.stories["lovecraft/the_call_of_cthulhu"].expectations)

    def test_every_dated_control_is_in_the_manifest(self):
        dates = composition_sources.load_owner_dates(_CONTROL_DATES)
        self.assertTrue(set(dates) <= set(self.stories))

    def test_the_validation_dates_cover_exactly_the_nine_stories(self):
        dates = composition_sources.load_owner_dates(_VALIDATION_DATES)
        self.assertEqual(set(self.EXPECTED_ORDER), set(dates))

    def test_the_validation_dates_copy_the_control_entries_unchanged(self):
        def stories(path):
            return json.loads(path.read_text(encoding="utf-8"))["stories"]

        validation = stories(_VALIDATION_DATES)
        for story_id, entry in stories(_CONTROL_DATES).items():
            self.assertEqual(entry, validation[story_id])

    def test_sunburn_is_dated_before_the_mars_flip(self):
        dates = composition_sources.load_owner_dates(_VALIDATION_DATES)
        sunburn = dates["mass_quantities/a_case_of_sunburn__fontenay"]
        mars = next(
            fact
            for fact in fact_table.default_table().facts
            if fact.fact_id == "mars_thick_atmosphere"
        )
        self.assertLess(
            heinlein_temporal.month_range(sunburn.latest)[1],
            heinlein_temporal.month_range(mars.change_at)[0],
        )

    def test_a_lower_bound_is_set_only_where_a_source_dates_the_writing(self):
        dates = composition_sources.load_owner_dates(_VALIDATION_DATES)
        for story_id, entry in dates.items():
            with self.subTest(story_id):
                if entry.earliest is None:
                    self.assertTrue(
                        any("No lower bound" in caveat for caveat in entry.caveats)
                    )
                else:
                    self.assertIn("written", entry.basis)

    def test_a_fake_smoke_run_dates_the_controls_and_writes_the_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "smoke"
            summary = run_worldcon_spike.run_spike(
                run_worldcon_spike.RunnerOptions(
                    manifest_path=_VALIDATION_MANIFEST,
                    output_root=root,
                    include_heinlein=True,
                    include_heinlein_temporal=True,
                    analysis_date="2026-12-10",
                    composition_dates_file=_CONTROL_DATES,
                )
            )
            self.assertEqual("complete", summary["status"])
            self.assertTrue(
                (root / run_worldcon_spike.MANIFEST_SNAPSHOT_FILENAME).is_file()
            )
            self.assertEqual(
                [], summary["plan"]["composition_dates"]["stories_without_dates"]
            )
            latest = {}
            for story in summary["stories"]:
                data = sidecar.load_json(pathlib.Path(story["sidecar_path"]))
                record = data["analyses"]["heinlein_temporal"][0]
                latest[story["story_id"]] = record["composition"]["latest"]
            self.assertEqual(
                {
                    "mass_quantities/the_perfect_tribute__andrews": "1906-07",
                    "mass_quantities/he_walked_around_the_horses__piper": "1948-04",
                },
                latest,
            )


class WorldconRequestRecordTest(unittest.TestCase):
    """Request records make the tool-forcing request observable per attempt."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, name, backend, **updates):
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                _heinlein_options(self.root / name, **updates)
            )
        raw_root = pathlib.Path(summary["stories"][0]["raw_response_path"])
        return summary, raw_root.parent if raw_root.is_file() else raw_root

    @staticmethod
    def _record(raw_root, filename):
        return json.loads((raw_root / filename).read_text(encoding="utf-8"))

    def test_every_model_stage_writes_a_request_record(self):
        spy = _SpyBackend()
        _summary, raw_root = self._run("records", spy)
        stages = {
            "sf_evidence": run_worldcon_spike.EVIDENCE_TOOL_NAME,
            "sf_knight": run_worldcon_spike.KNIGHT_TOOL_NAME,
            "sf_suvin_novum": run_worldcon_spike.SUVIN_TOOL_NAME,
            "sf_heinlein": run_worldcon_spike.HEINLEIN_TOOL_NAME,
        }
        for stage, tool_name in stages.items():
            record = self._record(raw_root, f"request-{stage}.json")
            self.assertEqual(
                run_worldcon_spike.REQUEST_RECORD_VERSION, record["version"]
            )
            self.assertEqual(stage, record["stage"])
            self.assertEqual(1, record["attempt"])
            self.assertEqual("tool_call", record["outcome"])
            self.assertEqual("runner", record["request_source"])
            self.assertEqual(tool_name, record["request"]["tool"]["name"])
            self.assertIsInstance(record["request"]["tool"]["input_schema"], dict)
            self.assertEqual(
                record["effective_max_tokens"], record["request"]["max_tokens"]
            )
        self.assertEqual(4, len(list(raw_root.glob("request-*.json"))))

    def test_request_records_hold_no_prompt_story_text_path_or_credential(self):
        spy = _SpyBackend()
        _summary, raw_root = self._run("secrets", spy)
        texts = [
            path.read_text(encoding="utf-8") for path in raw_root.glob("request-*.json")
        ]
        self.assertTrue(texts)
        for system, user in zip(spy.systems, spy.users):
            payload = json.loads(user)
            strings = [
                value
                for value in _all_strings(payload)
                if len(value) > 120 and not value.startswith("sf")
            ]
            self.assertTrue(strings)
            for text in texts:
                self.assertNotIn(system[:80], text)
                self.assertNotIn(max(strings, key=len)[:80], text)
        for text in texts:
            self.assertNotIn(str(self.root), text)
            self.assertNotIn(str(self.root.resolve()), text)
            self.assertNotIn("/Users/", text)
            self.assertNotIn("api_key", text.lower())

    def test_request_files_are_not_listed_as_raw_attempts_in_the_index(self):
        _summary, raw_root = self._run("index", _SpyBackend())
        index = json.loads((raw_root / "index.json").read_text(encoding="utf-8"))
        listed = [
            attempt
            for stage in index["stages"].values()
            for attempt in stage["attempts"]
        ]
        self.assertTrue(listed)
        self.assertFalse([path for path in listed if "request-" in path])

    def test_a_truncation_retry_records_both_attempts(self):
        backend = _FailOnceBackend(
            llm_backend.TruncatedResponseError(
                "truncated",
                stop_reason="max_tokens",
                max_tokens=4096,
                input_tokens=5,
                output_tokens=7,
                raw_content="partial",
            ),
            run_worldcon_spike.EVIDENCE_TOOL_NAME,
        )
        _summary, raw_root = self._run("retry", backend)
        first = self._record(raw_root, "request-sf_evidence.json")
        second = self._record(raw_root, "request-sf_evidence-attempt-2.json")
        self.assertEqual((1, "truncation", 4096), self._fields(first))
        self.assertEqual((2, "tool_call", 8192), self._fields(second))
        self.assertEqual(4096, first["request"]["max_tokens"])
        self.assertEqual(8192, second["request"]["max_tokens"])

    def test_a_terminal_failure_records_every_attempt(self):
        backend = _AlwaysTruncatedBackend(run_worldcon_spike.KNIGHT_TOOL_NAME)
        _summary, raw_root = self._run("terminal", backend)
        self.assertEqual(
            (1, "truncation", 4096),
            self._fields(self._record(raw_root, "request-sf_knight.json")),
        )
        self.assertEqual(
            (2, "truncation", 8192),
            self._fields(self._record(raw_root, "request-sf_knight-attempt-2.json")),
        )
        self.assertTrue((raw_root / "sf_knight-backend-error-attempt-2.json").exists())
        self.assertFalse((raw_root / "request-sf_knight-attempt-3.json").exists())

    def test_the_text_fallback_and_a_missing_tool_call_are_labelled(self):
        _summary, raw_root = self._run("fallback", _NoToolCallJsonBackend())
        record = self._record(raw_root, "request-sf_evidence.json")
        self.assertEqual("text_fallback", record["outcome"])
        _summary, raw_root = self._run("empty", _EmptyNoToolCallBackend())
        record = self._record(raw_root, "request-sf_evidence.json")
        self.assertEqual("no_tool_call", record["outcome"])

    def test_the_openai_backend_reports_the_provider_request_it_built(self):
        client = _OpenAIShapedClient()
        with patch("openai.OpenAI", return_value=client):
            backend = openai_backend.OpenAIBackend()
        _summary, raw_root = self._run("provider", backend)
        record = self._record(raw_root, "request-sf_evidence.json")
        self.assertEqual("provider", record["request_source"])
        sent = next(
            request
            for request in client.requests
            if request["tools"][0]["function"]["name"]
            == run_worldcon_spike.EVIDENCE_TOOL_NAME
        )
        expected = {key: value for key, value in sent.items() if key != "messages"}
        self.assertEqual(expected, record["request"])
        function = record["request"]["tools"][0]["function"]
        self.assertIn("strict", function)
        self.assertEqual(
            {
                "type": "function",
                "function": {"name": run_worldcon_spike.EVIDENCE_TOOL_NAME},
            },
            record["request"]["tool_choice"],
        )
        self.assertNotIn("messages", record["request"])

    def test_request_records_do_not_affect_checkpoint_reuse(self):
        first = self._run("reuse", _SpyBackend())[0]
        self.assertEqual("complete", first["status"])
        unexpected = _UnexpectedBackend()
        second, raw_root = self._run("reuse", unexpected, resume=True)
        self.assertEqual("complete", second["status"])
        self.assertEqual(0, unexpected.calls)
        self.assertFalse(list(raw_root.glob("request-*.json")))

    @staticmethod
    def _fields(record):
        return (record["attempt"], record["outcome"], record["effective_max_tokens"])


def _all_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _all_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _all_strings(item)


# WI-SF-0131 trial 1, The Call of Cthulhu, sf_evidence (values copied from the
# persisted backend-error records, not read from them).
CTHULHU_INPUT_TOKENS = 18624
CTHULHU_OUTPUT_TOKENS = 8192
CTHULHU_RAW_CONTENT = '{"content": "", "tool_calls": []}'

# The stage fingerprint of a fixed input with no reasoning setting, computed
# with the runner as it was before WI-SF-0139. It must not change, so runs
# without the setting keep reusing their checkpoints.
FINGERPRINT_WITHOUT_REASONING_EFFORT = (
    "1c93f564b6d47fe930d7de685837186ef27658424124c0e12a8213f6cae80934"
)
FINGERPRINT_INPUT_KEYS = [
    "backend_kind",
    "base_url",
    "max_tokens",
    "model",
    "payload_sha256",
    "stage",
    "system_prompt_sha256",
    "temperature",
    "tool_schema_sha256",
    "version",
]


class _TruncateWithReasoningOnceBackend:
    """Cut off the first evidence call with reasoning only, then succeed."""

    def __init__(self):
        self.delegate = run_worldcon_spike.DeterministicSpikeBackend()
        self.evidence_calls = 0
        self.reasoning = "Checking each paragraph for the novum. " * 50

    def complete(self, **kwargs):
        if kwargs["tool"]["name"] == run_worldcon_spike.EVIDENCE_TOOL_NAME:
            self.evidence_calls += 1
            if self.evidence_calls == 1:
                raise llm_backend.TruncatedResponseError(
                    "truncated",
                    stop_reason="length",
                    max_tokens=kwargs["max_tokens"],
                    input_tokens=CTHULHU_INPUT_TOKENS,
                    output_tokens=CTHULHU_OUTPUT_TOKENS,
                    raw_content=CTHULHU_RAW_CONTENT,
                    output_split=llm_backend.output_split(
                        llm_backend.OUTPUT_SPLIT_CHARACTERS,
                        reasoning=len(self.reasoning),
                        answer=0,
                        source="message.reasoning",
                    ),
                    reasoning_content=self.reasoning,
                )
            response = self.delegate.complete(**kwargs)
            response.output_split = llm_backend.output_split(
                llm_backend.OUTPUT_SPLIT_TOKENS,
                reasoning=4000,
                answer=553,
                source="usage.completion_tokens_details.reasoning_tokens",
            )
            return response
        return self.delegate.complete(**kwargs)


class WorldconReasoningRecordTest(unittest.TestCase):
    """WI-SF-0139: the output split per attempt and the reasoning setting."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.manifest_path = run_worldcon_spike.DEFAULT_MANIFEST

    def tearDown(self):
        self.tmp.cleanup()

    def _options(self, **updates):
        return run_worldcon_spike.RunnerOptions(
            manifest_path=self.manifest_path,
            output_root=self.root / "out",
            max_stories=1,
            **updates,
        )

    def test_split_is_recorded_on_truncation_and_on_success(self):
        backend = _TruncateWithReasoningOnceBackend()
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(self._options())
        self.assertEqual("complete", summary["status"])
        raw_root = pathlib.Path(summary["stories"][0]["raw_response_path"])
        failed = json.loads(
            (raw_root / "sf_evidence-backend-error.json").read_text(encoding="utf-8")
        )
        self.assertEqual(CTHULHU_RAW_CONTENT, failed["raw_content"])
        self.assertEqual(backend.reasoning, failed["reasoning_content"])
        self.assertEqual(
            {
                "available": True,
                "unit": "characters",
                "reasoning": len(backend.reasoning),
                "answer": 0,
                "source": "message.reasoning",
            },
            failed["output_split"],
        )
        retried = json.loads(
            (raw_root / "sf_evidence-attempt-2.json").read_text(encoding="utf-8")
        )
        self.assertEqual("tokens", retried["output_split"]["unit"])
        self.assertEqual(4000, retried["output_split"]["reasoning"])
        # A stage whose backend does not measure the split records it as
        # unavailable, never as zero reasoning.
        knight = json.loads(
            (raw_root / f"{run_worldcon_spike.KNIGHT_STAGE}.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual({"available": False}, knight["output_split"])

    def test_failure_without_a_split_records_unavailable(self):
        backend = _AlwaysTruncatedBackend(run_worldcon_spike.KNIGHT_TOOL_NAME)
        with patch.object(run_worldcon_spike, "_make_backend", return_value=backend):
            summary = run_worldcon_spike.run_spike(
                self._options(stop_on_first_failure=True)
            )
        raw_root = pathlib.Path(summary["stories"][0]["raw_response_path"])
        for name in (
            "sf_knight-backend-error.json",
            "sf_knight-backend-error-attempt-2.json",
        ):
            failed = json.loads((raw_root / name).read_text(encoding="utf-8"))
            self.assertEqual({"available": False}, failed["output_split"])
            self.assertIsNone(failed["reasoning_content"])
            self.assertEqual("partial", failed["raw_content"])

    def test_text_fallback_keeps_reasoning_text_with_the_attempt(self):
        class FallbackBackend:
            def __init__(self):
                self.delegate = run_worldcon_spike.DeterministicSpikeBackend()

            def complete(self, **kwargs):
                if kwargs["tool"]["name"] == run_worldcon_spike.EVIDENCE_TOOL_NAME:
                    raise llm_backend.NoToolCallError(
                        "no tool call",
                        input_tokens=CTHULHU_INPUT_TOKENS,
                        output_tokens=120,
                        raw_content="not json at all",
                        output_split=llm_backend.output_split(
                            llm_backend.OUTPUT_SPLIT_CHARACTERS,
                            reasoning=8,
                            answer=15,
                            source="message.reasoning",
                        ),
                        reasoning_content="thinking",
                    )
                return self.delegate.complete(**kwargs)

        with patch.object(
            run_worldcon_spike, "_make_backend", return_value=FallbackBackend()
        ):
            summary = run_worldcon_spike.run_spike(
                self._options(stop_on_first_failure=True)
            )
        raw_path = pathlib.Path(summary["stories"][0]["raw_response_path"])
        raw_root = raw_path if raw_path.is_dir() else raw_path.parent
        saved = json.loads(
            (raw_root / f"{run_worldcon_spike.EVIDENCE_STAGE}.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual("not json at all", saved["text"])
        self.assertEqual("thinking", saved["reasoning_content"])
        self.assertEqual(8, saved["output_split"]["reasoning"])

    def _fingerprint(self, **updates):
        options = run_worldcon_spike.RunnerOptions(
            backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
            model="gpt-oss:20b",
            base_url="http://127.0.0.1:11435/v1",
            max_tokens=8192,
            temperature=0.0,
            **updates,
        )
        return run_worldcon_spike._model_stage_fingerprint(
            stage=run_worldcon_spike.EVIDENCE_STAGE,
            options=options,
            system_prompt="system",
            payload={"story": "text"},
            tool_schema={"name": "t"},
        )

    def test_fingerprint_is_unchanged_without_the_setting(self):
        fingerprint = self._fingerprint()
        self.assertEqual(FINGERPRINT_WITHOUT_REASONING_EFFORT, fingerprint["sha256"])
        self.assertEqual(FINGERPRINT_INPUT_KEYS, sorted(fingerprint["inputs"]))

    def test_fingerprint_records_the_setting_when_set(self):
        fingerprint = self._fingerprint(reasoning_effort="low")
        self.assertEqual("low", fingerprint["inputs"]["reasoning_effort"])
        self.assertNotEqual(FINGERPRINT_WITHOUT_REASONING_EFFORT, fingerprint["sha256"])
        self.assertNotEqual(
            fingerprint["sha256"], self._fingerprint(reasoning_effort="high")["sha256"]
        )

    def test_setting_is_rejected_for_other_backends(self):
        for backend_kind in (
            run_worldcon_spike.FAKE_BACKEND,
            run_worldcon_spike.OPENAI_BACKEND,
            run_worldcon_spike.ANTHROPIC_BACKEND,
        ):
            with self.subTest(backend_kind=backend_kind):
                with self.assertRaisesRegex(ValueError, "--reasoning-effort"):
                    run_worldcon_spike.run_spike(
                        self._options(
                            backend_kind=backend_kind,
                            reasoning_effort="low",
                            dry_run=True,
                        )
                    )

    def test_run_configuration_records_the_setting_only_when_set(self):
        unset = run_worldcon_spike.run_spike(
            self._options(
                backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                base_url="http://127.0.0.1:11435/v1",
                dry_run=True,
            )
        )
        self.assertNotIn("reasoning_effort", unset["plan"])
        set_ = run_worldcon_spike.run_spike(
            self._options(
                backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                base_url="http://127.0.0.1:11435/v1",
                reasoning_effort="medium",
                dry_run=True,
            )
        )
        self.assertEqual("medium", set_["plan"]["reasoning_effort"])

    def test_backend_is_built_with_the_setting(self):
        with patch("openai.OpenAI"):
            built = run_worldcon_spike._make_backend(
                run_worldcon_spike.RunnerOptions(
                    backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                    base_url="http://127.0.0.1:11435/v1",
                    reasoning_effort="low",
                )
            )
            unset = run_worldcon_spike._make_backend(
                run_worldcon_spike.RunnerOptions(
                    backend_kind=run_worldcon_spike.OPENAI_COMPATIBLE_BACKEND,
                    base_url="http://127.0.0.1:11435/v1",
                )
            )
        self.assertIsInstance(built, openai_backend.OpenAIBackend)
        self.assertEqual("low", built.reasoning_effort)
        self.assertIsNone(unset.reasoning_effort)

    def test_command_line_option(self):
        args = run_worldcon_spike._parse_args(
            ["--backend", "openai-compatible", "--reasoning-effort", "low"]
        )
        self.assertEqual(
            "low", run_worldcon_spike._options_from_args(args).reasoning_effort
        )
        self.assertIsNone(
            run_worldcon_spike._options_from_args(
                run_worldcon_spike._parse_args([])
            ).reasoning_effort
        )
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            run_worldcon_spike._parse_args(["--reasoning-effort", "maximum"])


if __name__ == "__main__":
    unittest.main()
