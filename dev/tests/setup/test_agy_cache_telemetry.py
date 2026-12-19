import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "dev/automation/agy-cache-telemetry/collect.py"

SPEC = importlib.util.spec_from_file_location("agy_cache_telemetry", MODULE_PATH)
assert SPEC and SPEC.loader
collect = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = collect
SPEC.loader.exec_module(collect)


def _write_transcript(brain_dir: Path, conv_id: str, entries: list[dict | str]) -> Path:
    log_dir = brain_dir / conv_id / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "transcript.jsonl"
    lines = [entry if isinstance(entry, str) else json.dumps(entry) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _planner(
    step_index: int,
    created_at: str,
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int = 100,
    model: str | None = "gemini-helium-high",
    status: str = "DONE",
) -> dict:
    entry = {
        "step_index": step_index,
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "status": status,
        "created_at": created_at,
        "input_tokens": input_tokens,
        "cache_read_tokens": cache_read_tokens,
        "output_tokens": output_tokens,
    }
    if model is not None:
        entry["model"] = model
    return entry


class GapBucketTests(unittest.TestCase):
    def test_boundaries(self):
        cases = [
            (0.0, "<5m"),
            (299.9, "<5m"),
            (300.0, "5m-30m"),
            (1799.9, "5m-30m"),
            (1800.0, "30m-60m"),
            (3599.9, "30m-60m"),
            (3600.0, "1h-3h"),
            (10799.9, "1h-3h"),
            (10800.0, "3h-6h"),
            (21599.9, "3h-6h"),
            (21600.0, "6h+"),
            (86400.0, "6h+"),
        ]
        for seconds, expected in cases:
            with self.subTest(seconds=seconds):
                self.assertEqual(collect.bucket_gap(seconds), expected)


class ParsingAndCompactionTests(unittest.TestCase):
    def test_pairwise_observations_and_edge_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            path = _write_transcript(
                brain,
                "conv-1",
                [
                    {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-19T00:00:00Z"},
                    _planner(1, "2026-12-19T00:00:00Z", 10000, 0, model=None),
                    _planner(2, "2026-12-19T00:02:00Z", 2000, 8000, output_tokens=250, model="gemini-helium-high"),
                    {"step_index": 3, "type": "CHECKPOINT", "created_at": "2026-12-19T00:10:00Z"},
                    _planner(4, "2026-12-19T00:12:00Z", 1000, 9000, output_tokens=50, model="gemini-helium-high", status="CANCELED"),
                    _planner(5, "2026-12-19T01:12:00Z", 5000, 0, model="gemini-4-neon-xhigh"),
                    _planner(6, "2026-12-19T01:11:00Z", 3000, 0, model="gemini-4-neon-xhigh"),
                    '{"step_index": 7, "type": "PLANNER_RESPONSE", "truncated',
                ],
            )
            observations, planner_count = collect.parse_transcript("conv-1", path)

        self.assertEqual(planner_count, 5)
        self.assertEqual(len(observations), 4)

        first = observations[0]
        self.assertEqual(first.step_index, 2)
        self.assertEqual(first.prev_model, "unknown")
        self.assertEqual(first.model, "gemini-helium-high")
        self.assertFalse(first.same_model)
        self.assertEqual(first.gap_seconds, 120.0)
        self.assertEqual(first.gap_bucket, "<5m")
        self.assertEqual(first.total_input_tokens, 10000)
        self.assertEqual(first.prev_total_input_tokens, 10000)
        self.assertTrue(first.cache_hit)
        self.assertEqual(first.cache_hit_pct, 80.0)
        self.assertFalse(first.post_compaction)
        self.assertEqual(first.created_at_ns, 1797638520_000_000_000)

        after_checkpoint = observations[1]
        self.assertEqual(after_checkpoint.step_index, 4)
        self.assertTrue(after_checkpoint.same_model)
        self.assertEqual(after_checkpoint.gap_bucket, "5m-30m")
        self.assertTrue(after_checkpoint.post_compaction)
        self.assertEqual(after_checkpoint.status, "CANCELED")

        after_drop = observations[2]
        self.assertEqual(after_drop.step_index, 5)
        self.assertEqual(after_drop.gap_bucket, "1h-3h")
        self.assertFalse(after_drop.cache_hit)
        self.assertEqual(after_drop.cache_hit_pct, 0.0)
        self.assertTrue(after_drop.post_compaction)

        clamped_gap = observations[3]
        self.assertEqual(clamped_gap.gap_seconds, 0.0)
        self.assertEqual(clamped_gap.gap_bucket, "<5m")
        self.assertFalse(clamped_gap.post_compaction)

    def test_drop_threshold_is_strictly_below_sixty_percent(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            path = _write_transcript(
                brain,
                "conv-drop",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 10000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 6000, 0),
                    _planner(3, "2026-12-19T00:02:00Z", 3599, 0),
                ],
            )
            observations, _ = collect.parse_transcript("conv-drop", path)

        self.assertFalse(observations[0].post_compaction)
        self.assertTrue(observations[1].post_compaction)

    def test_checkpoint_after_watermark_still_marks_next_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            path = _write_transcript(
                brain,
                "conv-wm",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 10000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 2000, 9000),
                    {"step_index": 3, "type": "CHECKPOINT", "created_at": "2026-12-19T00:02:00Z"},
                    _planner(4, "2026-12-19T00:03:00Z", 2000, 9500),
                ],
            )
            observations, _ = collect.parse_transcript("conv-wm", path, last_step_index=2)

        self.assertEqual([obs.step_index for obs in observations], [4])
        self.assertTrue(observations[0].post_compaction)


class OtlpPayloadTests(unittest.TestCase):
    def test_trace_log_and_heartbeat_structure(self):
        obs = collect.TurnObservation(
            conversation_id="conv-abc",
            step_index=7,
            created_at_ns=1797638400_000_000_000,
            model="gemini-helium-high",
            prev_model="gemini-helium-high",
            same_model=True,
            gap_seconds=42.5,
            gap_bucket="<5m",
            input_tokens=1000,
            cache_read_tokens=9000,
            total_input_tokens=10000,
            output_tokens=123,
            cache_hit=True,
            cache_hit_pct=90.0,
            prev_total_input_tokens=9500,
            post_compaction=False,
            status="DONE",
        )
        traces = collect.build_traces_payload([obs], "input-check")
        logs = collect.build_logs_payload([obs], "input-check")

        resource_attrs = {a["key"]: a["value"] for a in traces["resourceSpans"][0]["resource"]["attributes"]}
        self.assertEqual(
            resource_attrs,
            {
                "service.namespace": {"stringValue": "agy-cache"},
                "service.name": {"stringValue": "agy-cache-collector"},
                "deployment.environment.name": {"stringValue": "input-check"},
            },
        )
        span = traces["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
        record = logs["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]
        self.assertEqual(span["name"], "agy-cache turn")
        self.assertEqual(span["startTimeUnixNano"], "1797638400000000000")
        self.assertEqual(span["endTimeUnixNano"], "1797638400000000000")
        self.assertEqual(record["timeUnixNano"], "1797638400000000000")
        self.assertEqual(span["traceId"], record["traceId"])
        self.assertEqual(span["spanId"], record["spanId"])

        span_attrs = {a["key"]: a["value"] for a in span["attributes"]}
        self.assertEqual(span_attrs["cache_hit"], {"boolValue": True})
        self.assertEqual(span_attrs["step_index"], {"intValue": "7"})
        self.assertEqual(span_attrs["cache_hit_pct"], {"doubleValue": 90.0})
        self.assertEqual(span_attrs["gap_bucket"], {"stringValue": "<5m"})

        beat = collect.build_heartbeat_span("ok", 300, 1, 1, now_ns=1797638500_000_000_000)
        beat_attrs = {a["key"]: a["value"] for a in beat["attributes"]}
        self.assertEqual(beat["name"], "heartbeat agy-cache-collect")
        self.assertEqual(beat_attrs["monitor"], {"stringValue": "agy-cache-collect"})
        self.assertEqual(beat_attrs["monitor.status"], {"stringValue": "ok"})
        self.assertEqual(beat_attrs["monitor.label"], {"stringValue": "Antigravity prompt cache"})
        self.assertEqual(beat_attrs["monitor.interval_s"], {"intValue": "300"})
        self.assertEqual(beat_attrs["monitor.late_after_s"], {"intValue": "900"})


class EnvAndRunTests(unittest.TestCase):
    def test_env_file_and_header_decoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "endpoints.env"
            env_file.write_text(
                "# comment\n"
                "export OTEL_EXPORTER_OTLP_ENDPOINT='http://127.0.0.1:45080/api/default/'\n"
                'OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic%20abc%3D,stream-name=default"\n',
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                config = collect.load_endpoint_config(env_file)

        self.assertIsNotNone(config)
        self.assertEqual(config.endpoint, "http://127.0.0.1:45080/api/default")
        self.assertEqual(config.headers, {"Authorization": "Basic abc=", "stream-name": "default"})

    def test_missing_endpoints_env_exits_zero_without_writing_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            state = Path(tmp) / "state.json"
            missing_env = Path(tmp) / "does-not-exist.env"
            _write_transcript(
                brain,
                "conv-1",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 1000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 200, 900),
                ],
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                rc = collect.run_collect(brain, state, missing_env, "local", 300, dry_run=False)

            self.assertEqual(rc, 0)
            self.assertFalse(state.exists())

    def test_idempotent_reruns_and_incremental_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            state = Path(tmp) / "state.json"
            env_file = Path(tmp) / "endpoints.env"
            env_file.write_text(
                "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:9999/api/default\n"
                "OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20dGVzdA==\n",
                encoding="utf-8",
            )
            path = _write_transcript(
                brain,
                "conv-1",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 1000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 200, 900),
                ],
            )
            calls = []

            def fake_post(_config, endpoint_path, payload):
                calls.append((endpoint_path, payload))

            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(collect, "post_otlp", side_effect=fake_post):
                fixed_now = collect.parse_timestamp_ns("2026-12-19T01:00:00Z")[1]
                self.assertEqual(collect.run_collect(brain, state, env_file, "local", 300, dry_run=False, now_ns=fixed_now), 0)
                self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {"conv-1": 2})
                turn_spans_run1 = [
                    s for p, body in calls if p == "/v1/traces"
                    for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"]
                    if s["name"] == "agy-cache turn"
                ]
                self.assertEqual(len(turn_spans_run1), 1)

                calls.clear()
                self.assertEqual(collect.run_collect(brain, state, env_file, "local", 300, dry_run=False, now_ns=fixed_now), 0)
                turn_spans_run2 = [
                    s for p, body in calls if p == "/v1/traces"
                    for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"]
                    if s["name"] == "agy-cache turn"
                ]
                heartbeats_run2 = [
                    s for p, body in calls if p == "/v1/traces"
                    for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"]
                    if s["name"] == "heartbeat agy-cache-collect"
                ]
                self.assertEqual(len(turn_spans_run2), 0)
                self.assertEqual(len(heartbeats_run2), 1)

                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(_planner(3, "2026-12-19T00:10:00Z", 300, 900)) + "\n")

                calls.clear()
                self.assertEqual(collect.run_collect(brain, state, env_file, "local", 300, dry_run=False, now_ns=fixed_now), 0)
                self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {"conv-1": 3})
                turn_spans_run3 = [
                    s for p, body in calls if p == "/v1/traces"
                    for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"]
                    if s["name"] == "agy-cache turn"
                ]
                self.assertEqual(len(turn_spans_run3), 1)

    def test_post_failure_keeps_watermark_and_sends_error_heartbeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            state = Path(tmp) / "state.json"
            env_file = Path(tmp) / "endpoints.env"
            env_file.write_text(
                "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:9999/api/default\n"
                "OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20dGVzdA==\n",
                encoding="utf-8",
            )
            _write_transcript(
                brain,
                "conv-1",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 1000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 200, 900),
                ],
            )
            heartbeats = []

            def fail_logs(_config, endpoint_path, payload):
                if endpoint_path == "/v1/logs":
                    raise RuntimeError("boom")
                for span in payload["resourceSpans"][0]["scopeSpans"][0]["spans"]:
                    if span["name"] == "heartbeat agy-cache-collect":
                        heartbeats.append(span)

            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(collect, "post_otlp", side_effect=fail_logs):
                fixed_now = collect.parse_timestamp_ns("2026-12-19T01:00:00Z")[1]
                rc = collect.run_collect(brain, state, env_file, "local", 300, dry_run=False, now_ns=fixed_now)

            self.assertEqual(rc, 1)
            self.assertFalse(state.exists())
            self.assertEqual(len(heartbeats), 1)
            attrs = {a["key"]: a["value"] for a in heartbeats[0]["attributes"]}
            self.assertEqual(attrs["monitor.status"], {"stringValue": "error"})
            self.assertEqual(heartbeats[0]["events"][0]["name"], "exception")

    def test_dry_run_prints_summary_without_posting_or_saving_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            state = Path(tmp) / "state.json"
            _write_transcript(
                brain,
                "conv-1",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 1000, 0, model="gemini-helium-high"),
                    _planner(2, "2026-12-19T00:01:00Z", 200, 800, model="gemini-helium-high"),
                ],
            )
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf), mock.patch.object(collect, "post_otlp") as mocked_post:
                rc = collect.run_collect(brain, state, Path(tmp) / "none.env", "local", 300, dry_run=True)

            self.assertEqual(rc, 0)
            mocked_post.assert_not_called()
            self.assertFalse(state.exists())
            output = buf.getvalue()
            self.assertIn("gemini-helium-high", output)
            self.assertIn("<5m", output)
            self.assertIn("100.0%", output)

    def test_old_observations_past_ingest_window_advance_watermark_without_posting(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            state = Path(tmp) / "state.json"
            env_file = Path(tmp) / "endpoints.env"
            env_file.write_text(
                "OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:9999/api/default\n"
                "OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20dGVzdA==\n",
                encoding="utf-8",
            )
            _write_transcript(
                brain,
                "conv-old",
                [
                    _planner(1, "2026-10-15T00:00:00Z", 1000, 0),
                    _planner(2, "2026-10-15T00:01:00Z", 200, 900),
                ],
            )
            _write_transcript(
                brain,
                "conv-new",
                [
                    _planner(1, "2026-12-19T00:00:00Z", 1000, 0),
                    _planner(2, "2026-12-19T00:01:00Z", 200, 900),
                ],
            )
            calls = []

            def fake_post(_config, endpoint_path, payload):
                calls.append((endpoint_path, payload))

            with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(collect, "post_otlp", side_effect=fake_post):
                fixed_now = collect.parse_timestamp_ns("2026-12-19T01:00:00Z")[1]
                rc = collect.run_collect(brain, state, env_file, "local", 300, dry_run=False, now_ns=fixed_now)

            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {"conv-new": 2, "conv-old": 2})
            turn_spans = [
                s for p, body in calls if p == "/v1/traces"
                for s in body["resourceSpans"][0]["scopeSpans"][0]["spans"]
                if s["name"] == "agy-cache turn"
            ]
            self.assertEqual(len(turn_spans), 1)
            attrs = {a["key"]: a["value"] for a in turn_spans[0]["attributes"]}
            self.assertEqual(attrs["conversation_id"], {"stringValue": "conv-new"})

    def test_launchd_plist_sets_interactive_process_type(self):
        raw = collect.build_launchd_plist(
            Path("/repo/dev/automation/agy-cache-telemetry/collect.py"),
            "/opt/homebrew/bin/uv",
            Path("/state/agy-cache-telemetry.log"),
            300,
        )
        plist = plistlib.loads(raw)
        self.assertEqual(plist["Label"], "com.ramtoshiya.agy-cache-telemetry")
        self.assertEqual(plist["ProcessType"], "Interactive")
        self.assertEqual(plist["StartInterval"], 300)
        self.assertTrue(plist["RunAtLoad"])
        self.assertIn("--offline", plist["ProgramArguments"])
        self.assertIn("/repo/dev/automation/agy-cache-telemetry/collect.py", plist["ProgramArguments"])


if __name__ == "__main__":
    unittest.main()
