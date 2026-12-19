"""Collect Antigravity prompt-cache observations from local transcripts and post OTLP JSON."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

SERVICE_NAMESPACE = "agy-cache"
SERVICE_NAME = "agy-cache-collector"
MONITOR_ID = "agy-cache-collect"
MONITOR_LABEL = "Antigravity prompt cache"
DEFAULT_INTERVAL_S = 300
LATE_AFTER_MULTIPLIER = 3
LAUNCHD_LABEL = "com.ramtoshiya.agy-cache-telemetry"
COMPACTION_DROP_RATIO = 0.6
MAX_INGEST_AGE_S = 4 * 3600
BATCH_SIZE = 200
REQUEST_TIMEOUT_S = 15
AGENT_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
DEFAULT_BRAIN_DIR = Path.home() / ".gemini/antigravity-cli/brain"
DEFAULT_ENV_FILE = Path.home() / ".config/telemetry/endpoints.env"

GAP_BUCKETS: tuple[tuple[float | None, str], ...] = (
    (300.0, "<5m"),
    (1800.0, "5m-30m"),
    (3600.0, "30m-60m"),
    (10800.0, "1h-3h"),
    (21600.0, "3h-6h"),
    (None, "6h+"),
)
BUCKET_ORDER = {label: index for index, (_, label) in enumerate(GAP_BUCKETS)}


@dataclass(frozen=True)
class TurnObservation:
    conversation_id: str
    step_index: int
    created_at_ns: int
    model: str
    prev_model: str
    same_model: bool
    gap_seconds: float
    gap_bucket: str
    input_tokens: int
    cache_read_tokens: int
    total_input_tokens: int
    output_tokens: int
    cache_hit: bool
    cache_hit_pct: float
    prev_total_input_tokens: int
    post_compaction: bool
    status: str

    def attributes(self) -> dict[str, Any]:
        return {
            "conversation_id": self.conversation_id,
            "step_index": self.step_index,
            "model": self.model,
            "prev_model": self.prev_model,
            "same_model": self.same_model,
            "gap_seconds": self.gap_seconds,
            "gap_bucket": self.gap_bucket,
            "input_tokens": self.input_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "total_input_tokens": self.total_input_tokens,
            "output_tokens": self.output_tokens,
            "cache_hit": self.cache_hit,
            "cache_hit_pct": self.cache_hit_pct,
            "prev_total_input_tokens": self.prev_total_input_tokens,
            "post_compaction": self.post_compaction,
            "status": self.status,
        }


@dataclass(frozen=True)
class EndpointConfig:
    endpoint: str
    headers: dict[str, str]


@dataclass(frozen=True)
class _PlannerTurn:
    step_index: int
    timestamp_s: float
    timestamp_ns: int
    model: str
    input_tokens: int
    cache_read_tokens: int
    output_tokens: int
    status: str

    @property
    def total_input_tokens(self) -> int:
        return self.input_tokens + self.cache_read_tokens


def default_state_file() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local/state"
    return base / "ramtoshiya/agy-cache-telemetry.json"


def bucket_gap(gap_seconds: float) -> str:
    for upper, label in GAP_BUCKETS:
        if upper is None or gap_seconds < upper:
            return label
    return GAP_BUCKETS[-1][1]


def parse_timestamp_ns(value: str) -> tuple[float, int] | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    delta = dt - epoch
    ns = (delta.days * 86400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1_000
    return ns / 1_000_000_000.0, ns


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def is_compaction_entry(entry: dict[str, Any]) -> bool:
    entry_type = str(entry.get("type", "")).upper()
    return "CHECKPOINT" in entry_type or "COMPACT" in entry_type


def _parse_planner_turn(entry: dict[str, Any]) -> _PlannerTurn | None:
    step_index = _to_int(entry.get("step_index"))
    parsed_ts = parse_timestamp_ns(entry.get("created_at"))
    input_tokens = _to_int(entry.get("input_tokens"))
    cache_read_tokens = _to_int(entry.get("cache_read_tokens"))
    output_tokens = _to_int(entry.get("output_tokens"))
    if None in (step_index, parsed_ts, input_tokens, cache_read_tokens, output_tokens):
        return None
    raw_model = entry.get("model")
    model = raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else "unknown"
    raw_status = entry.get("status")
    status = raw_status.strip() if isinstance(raw_status, str) and raw_status.strip() else "unknown"
    ts_s, ts_ns = parsed_ts
    return _PlannerTurn(
        step_index=step_index,
        timestamp_s=ts_s,
        timestamp_ns=ts_ns,
        model=model,
        input_tokens=input_tokens,
        cache_read_tokens=cache_read_tokens,
        output_tokens=output_tokens,
        status=status,
    )


def parse_transcript(
    conversation_id: str,
    transcript_path: Path,
    last_step_index: int | None = None,
) -> tuple[list[TurnObservation], int]:
    observations: list[TurnObservation] = []
    planner_count = 0
    prev: _PlannerTurn | None = None
    saw_compaction = False

    with transcript_path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            if is_compaction_entry(entry):
                saw_compaction = True
                continue
            if entry.get("type") != "PLANNER_RESPONSE":
                continue
            turn = _parse_planner_turn(entry)
            if turn is None:
                continue
            planner_count += 1
            if prev is not None:
                gap_seconds = round(max(0.0, turn.timestamp_s - prev.timestamp_s), 3)
                total_input = turn.total_input_tokens
                prev_total = prev.total_input_tokens
                hit = turn.cache_read_tokens > 0
                hit_pct = round(100.0 * turn.cache_read_tokens / total_input, 1) if total_input > 0 else 0.0
                dropped = prev_total > 0 and total_input < prev_total * COMPACTION_DROP_RATIO
                if last_step_index is None or turn.step_index > last_step_index:
                    observations.append(
                        TurnObservation(
                            conversation_id=conversation_id,
                            step_index=turn.step_index,
                            created_at_ns=turn.timestamp_ns,
                            model=turn.model,
                            prev_model=prev.model,
                            same_model=turn.model == prev.model,
                            gap_seconds=gap_seconds,
                            gap_bucket=bucket_gap(gap_seconds),
                            input_tokens=turn.input_tokens,
                            cache_read_tokens=turn.cache_read_tokens,
                            total_input_tokens=total_input,
                            output_tokens=turn.output_tokens,
                            cache_hit=hit,
                            cache_hit_pct=hit_pct,
                            prev_total_input_tokens=prev_total,
                            post_compaction=saw_compaction or dropped,
                            status=turn.status,
                        )
                    )
            prev = turn
            saw_compaction = False

    return observations, planner_count


def collect_observations(
    brain_dir: Path,
    watermark: dict[str, int],
) -> tuple[list[TurnObservation], int, int]:
    if not brain_dir.is_dir():
        return [], 0, 0
    observations: list[TurnObservation] = []
    conversations = 0
    planner_turns = 0
    for path in sorted(brain_dir.glob("*/.system_generated/logs/transcript.jsonl")):
        conversation_id = path.parts[-4]
        conversations += 1
        found, count = parse_transcript(conversation_id, path, watermark.get(conversation_id))
        observations.extend(found)
        planner_turns += count
    return observations, conversations, planner_turns


def load_watermark(state_file: Path) -> dict[str, int]:
    if not state_file.is_file():
        return {}
    data = json.loads(state_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    result: dict[str, int] = {}
    for key, value in data.items():
        if isinstance(key, str) and not isinstance(value, bool) and isinstance(value, int):
            result[key] = value
    return result


def save_watermark(state_file: Path, watermark: dict[str, int]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{state_file.name}.", dir=state_file.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(dict(sorted(watermark.items())), handle, indent=2)
            handle.write("\n")
        tmp_path.replace(state_file)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def parse_env_file(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def parse_otlp_headers(raw_headers: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for pair in raw_headers.split(","):
        if "=" not in pair:
            continue
        name, value = pair.split("=", 1)
        decoded_name = urllib.parse.unquote(name.strip())
        decoded_value = urllib.parse.unquote(value.strip())
        if decoded_name:
            headers[decoded_name] = decoded_value
    return headers


def load_endpoint_config(env_file: Path) -> EndpointConfig | None:
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    raw_headers = os.environ.get("OTEL_EXPORTER_OTLP_HEADERS", "").strip()
    if (not endpoint or not raw_headers) and env_file.is_file():
        file_values = parse_env_file(env_file)
        endpoint = endpoint or file_values.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        raw_headers = raw_headers or file_values.get("OTEL_EXPORTER_OTLP_HEADERS", "").strip()
    if not endpoint or not raw_headers:
        return None
    headers = parse_otlp_headers(raw_headers)
    if not headers:
        return None
    return EndpointConfig(endpoint=endpoint.rstrip("/"), headers=headers)


def otlp_attributes(values: dict[str, Any]) -> list[dict[str, Any]]:
    encoded: list[dict[str, Any]] = []
    for key, value in values.items():
        if isinstance(value, bool):
            encoded.append({"key": key, "value": {"boolValue": value}})
        elif isinstance(value, int):
            encoded.append({"key": key, "value": {"intValue": str(value)}})
        elif isinstance(value, float):
            encoded.append({"key": key, "value": {"doubleValue": value}})
        else:
            encoded.append({"key": key, "value": {"stringValue": str(value)}})
    return encoded


def _resource(environment: str) -> dict[str, Any]:
    return {
        "attributes": otlp_attributes(
            {
                "service.namespace": SERVICE_NAMESPACE,
                "service.name": SERVICE_NAME,
                "deployment.environment.name": environment,
            }
        )
    }


def _hex_id(seed: str, length: int) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:length]


def build_traces_payload(
    observations: list[TurnObservation],
    environment: str,
    extra_spans: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    spans: list[dict[str, Any]] = []
    for obs in observations:
        ts = str(obs.created_at_ns)
        seed = f"{SERVICE_NAMESPACE}:{obs.conversation_id}:{obs.step_index}"
        spans.append(
            {
                "traceId": _hex_id(f"trace:{seed}", 32),
                "spanId": _hex_id(f"span:{seed}", 16),
                "name": "agy-cache turn",
                "kind": 1,
                "startTimeUnixNano": ts,
                "endTimeUnixNano": ts,
                "attributes": otlp_attributes(obs.attributes()),
            }
        )
    if extra_spans:
        spans.extend(extra_spans)
    return {
        "resourceSpans": [
            {
                "resource": _resource(environment),
                "scopeSpans": [{"scope": {"name": SERVICE_NAMESPACE}, "spans": spans}],
            }
        ]
    }


def build_logs_payload(observations: list[TurnObservation], environment: str) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    for obs in observations:
        seed = f"{SERVICE_NAMESPACE}:{obs.conversation_id}:{obs.step_index}"
        message = (
            f"agy-cache {obs.model} {obs.gap_bucket} hit={obs.cache_hit} "
            f"({obs.cache_hit_pct:.1f}%) read={obs.cache_read_tokens} "
            f"in={obs.input_tokens} total={obs.total_input_tokens} "
            f"compaction={obs.post_compaction}"
        )
        records.append(
            {
                "timeUnixNano": str(obs.created_at_ns),
                "severityNumber": 9,
                "severityText": "info",
                "body": {"stringValue": message},
                "traceId": _hex_id(f"trace:{seed}", 32),
                "spanId": _hex_id(f"span:{seed}", 16),
                "attributes": otlp_attributes(obs.attributes()),
            }
        )
    return {
        "resourceLogs": [
            {
                "resource": _resource(environment),
                "scopeLogs": [{"scope": {"name": SERVICE_NAMESPACE}, "logRecords": records}],
            }
        ]
    }


def build_heartbeat_span(
    status: str,
    interval_s: int,
    turns_sent: int,
    conversations_scanned: int,
    now_ns: int | None = None,
    error: BaseException | None = None,
) -> dict[str, Any]:
    ts = str(now_ns if now_ns is not None else time.time_ns())
    span: dict[str, Any] = {
        "traceId": _hex_id(f"heartbeat:{MONITOR_ID}:{ts}", 32),
        "spanId": _hex_id(f"heartbeat-span:{MONITOR_ID}:{ts}", 16),
        "name": f"heartbeat {MONITOR_ID}",
        "kind": 1,
        "startTimeUnixNano": ts,
        "endTimeUnixNano": ts,
        "attributes": otlp_attributes(
            {
                "monitor": MONITOR_ID,
                "monitor.status": status,
                "monitor.label": MONITOR_LABEL,
                "monitor.interval_s": interval_s,
                "monitor.late_after_s": interval_s * LATE_AFTER_MULTIPLIER,
                "turns_sent": turns_sent,
                "conversations_scanned": conversations_scanned,
            }
        ),
    }
    if error is not None:
        span["status"] = {"code": 2}
        span["events"] = [
            {
                "name": "exception",
                "timeUnixNano": ts,
                "attributes": otlp_attributes(
                    {
                        "exception.type": type(error).__name__,
                        "exception.message": str(error),
                    }
                ),
            }
        ]
    return span


def post_otlp(config: EndpointConfig, path: str, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    headers = {**config.headers, "content-type": "application/json"}
    request = urllib.request.Request(
        f"{config.endpoint}{path}",
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
            answer = response.read().decode("utf-8", errors="replace")
            if response.status < 200 or response.status >= 300 or '"rejected' in answer:
                raise RuntimeError(f"{path}: {response.status} {answer}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{path}: {exc.code} {detail}") from exc


def format_dry_run_summary(
    observations: list[TurnObservation],
    conversations: int,
    planner_turns: int,
    environment: str,
) -> str:
    compactions = sum(1 for obs in observations if obs.post_compaction)
    lines = [
        f"Dry run (environment={environment})",
        f"Conversations scanned: {conversations}",
        f"PLANNER_RESPONSE entries: {planner_turns}",
        f"New pairwise observations: {len(observations)} (post-compaction: {compactions})",
    ]
    if not observations:
        return "\n".join(lines)

    groups: dict[tuple[str, str], list[TurnObservation]] = defaultdict(list)
    for obs in observations:
        groups[(obs.model, obs.gap_bucket)].append(obs)

    lines.append("")
    lines.append(
        f"{'model':<30} {'gap':<8} {'turns':>5} {'hits':>5} {'hit%':>6} "
        f"{'avg_tok%':>8} {'cache_read':>12} {'input':>10} {'comp':>4}"
    )
    lines.append("-" * 106)
    ordered = sorted(groups.items(), key=lambda item: (item[0][0], BUCKET_ORDER.get(item[0][1], 99)))
    for (model, bucket), items in ordered:
        turns = len(items)
        hits = sum(1 for obs in items if obs.cache_hit)
        hit_rate = 100.0 * hits / turns
        avg_tok_pct = sum(obs.cache_hit_pct for obs in items) / turns
        cache_read = sum(obs.cache_read_tokens for obs in items)
        input_tok = sum(obs.input_tokens for obs in items)
        comp = sum(1 for obs in items if obs.post_compaction)
        lines.append(
            f"{model:<30} {bucket:<8} {turns:>5} {hits:>5} {hit_rate:>5.1f}% "
            f"{avg_tok_pct:>7.1f}% {cache_read:>12,} {input_tok:>10,} {comp:>4}"
        )
    return "\n".join(lines)


def run_collect(
    brain_dir: Path,
    state_file: Path,
    env_file: Path,
    environment: str,
    interval_s: int,
    dry_run: bool,
    now_ns: int | None = None,
) -> int:
    watermark = load_watermark(state_file)
    observations, conversations, planner_turns = collect_observations(brain_dir, watermark)

    if dry_run:
        print(format_dry_run_summary(observations, conversations, planner_turns, environment))
        return 0

    config = load_endpoint_config(env_file)
    if config is None:
        print(f"telemetry endpoint config missing or incomplete ({env_file}), skipping")
        return 0

    updated = dict(watermark)
    current_ns = time.time_ns() if now_ns is None else now_ns
    cutoff_ns = current_ns - MAX_INGEST_AGE_S * 1_000_000_000
    eligible: list[TurnObservation] = []
    skipped_old = 0
    for obs in observations:
        if obs.created_at_ns < cutoff_ns:
            prev_step = updated.get(obs.conversation_id)
            if prev_step is None or obs.step_index > prev_step:
                updated[obs.conversation_id] = obs.step_index
            skipped_old += 1
        else:
            eligible.append(obs)
    if skipped_old:
        save_watermark(state_file, updated)

    sent = 0
    try:
        for start in range(0, len(eligible), BATCH_SIZE):
            batch = eligible[start : start + BATCH_SIZE]
            post_otlp(config, "/v1/traces", build_traces_payload(batch, environment))
            post_otlp(config, "/v1/logs", build_logs_payload(batch, environment))
            for obs in batch:
                prev_step = updated.get(obs.conversation_id)
                if prev_step is None or obs.step_index > prev_step:
                    updated[obs.conversation_id] = obs.step_index
            save_watermark(state_file, updated)
            sent += len(batch)
    except Exception as exc:
        try:
            beat = build_heartbeat_span("error", interval_s, sent, conversations, error=exc)
            post_otlp(config, "/v1/traces", build_traces_payload([], environment, extra_spans=[beat]))
        except Exception as beat_exc:
            print(f"failed to send error heartbeat: {beat_exc}", file=sys.stderr)
        print(f"collection failed after {sent} observations: {exc}", file=sys.stderr)
        return 1

    beat = build_heartbeat_span("ok", interval_s, sent, conversations)
    post_otlp(config, "/v1/traces", build_traces_payload([], environment, extra_spans=[beat]))
    print(f"sent {sent} observations from {conversations} conversations to {environment}")
    return 0


def _resolve_uv() -> str:
    homebrew_uv = Path("/opt/homebrew/bin/uv")
    if homebrew_uv.is_file() and os.access(homebrew_uv, os.X_OK):
        return str(homebrew_uv)
    found = shutil.which("uv")
    if found:
        return found
    raise FileNotFoundError("uv is required to install the LaunchAgent")


def agent_plist_path() -> Path:
    return Path.home() / "Library/LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def build_launchd_plist(script_path: Path, uv_path: str, log_path: Path, interval_s: int) -> bytes:
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [
            uv_path,
            "run",
            "--offline",
            "--no-project",
            "--managed-python",
            "--python",
            ">=3.11",
            "--no-config",
            "--exclude-newer",
            "3 days",
            "python",
            "-I",
            str(script_path),
            "--interval-s",
            str(interval_s),
        ],
        "EnvironmentVariables": {"PATH": AGENT_PATH},
        "StartInterval": interval_s,
        "RunAtLoad": True,
        "ProcessType": "Interactive",
        "StandardOutPath": str(log_path),
        "StandardErrorPath": str(log_path),
    }
    return plistlib.dumps(payload)


def _launch_domain() -> str:
    return f"gui/{os.getuid()}"


def _unload_agent() -> None:
    subprocess.run(
        ["launchctl", "bootout", f"{_launch_domain()}/{LAUNCHD_LABEL}"],
        capture_output=True,
        text=True,
        check=False,
    )


def install_agent(interval_s: int) -> int:
    plist_file = agent_plist_path()
    log_path = default_state_file().parent / "agy-cache-telemetry.log"
    uv_path = _resolve_uv()
    script_path = Path(__file__).resolve()
    plist_file.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    _unload_agent()
    plist_file.write_bytes(build_launchd_plist(script_path, uv_path, log_path, interval_s))
    subprocess.run(["launchctl", "bootstrap", _launch_domain(), str(plist_file)], check=True)
    print(f"Loaded {plist_file} (every {interval_s}s)")
    return 0


def uninstall_agent() -> int:
    plist_file = agent_plist_path()
    _unload_agent()
    plist_file.unlink(missing_ok=True)
    print(f"Removed {LAUNCHD_LABEL}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    command = "collect"
    if args_list and args_list[0] in {"collect", "install", "uninstall"}:
        command = args_list.pop(0)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--brain-dir", type=Path, default=DEFAULT_BRAIN_DIR)
    parser.add_argument("--state-file", type=Path, default=default_state_file())
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--interval-s", type=int, default=DEFAULT_INTERVAL_S)
    args = parser.parse_args(args_list)

    if command == "install":
        return install_agent(args.interval_s)
    if command == "uninstall":
        return uninstall_agent()
    environment = os.environ.get("TELEMETRY_ENVIRONMENT", "local")
    return run_collect(
        brain_dir=args.brain_dir,
        state_file=args.state_file,
        env_file=args.env_file,
        environment=environment,
        interval_s=args.interval_s,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
