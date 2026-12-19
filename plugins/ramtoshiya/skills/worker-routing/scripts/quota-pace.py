from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SIDES = ("claude", "gemini")
WEEK = timedelta(days=7)
LOOKBACK = timedelta(hours=24)
MIN_SPAN = timedelta(hours=6)
RESET_JITTER = timedelta(minutes=2)
ROUNDING = 1.0
KEEP = timedelta(days=8)
HISTORY_SCHEMA = 2
CLAUDE_HISTORY_METRIC = "895bb5f0186a2900bda8665dac046ba0cca7c482d5a59b80f3f02405b7da3aec"
QUOTIO_CLI = (
    "quotio-cli",
    "~/.local/bin/quotio-cli",
    "/Applications/Quotio.app/Contents/Helpers/quotio-cli",
    "/Applications/Quotio Beta.app/Contents/Helpers/quotio-cli",
)
GEMINI_WEEKLY_BUCKET = "gemini-weekly"
GEMINI_5H_BUCKET = "gemini-5h"
CLAUDE_5H_LABELS = ("5-hour limit", "Session limit", "Session")
QUOTIO_5H_NAMES = ("Session", "5h", "5-hour")
FIVE_HOUR_SECONDS = 18000
FIVE_HOUR_HOURS = 5.0
WAIT_CUTOFF = timedelta(minutes=30)
DEFAULT_WORK_HOURS = 0.5
MIN_FIVE_HOUR_ELAPSED_HOURS = 0.5
MIN_FIVE_HOUR_SPAN = timedelta(minutes=15)
FIVE_HOUR_KEEP = timedelta(hours=6)


@dataclass(frozen=True)
class Sample:
    at: datetime
    used: float
    resets_at: datetime


@dataclass(frozen=True)
class Limit:
    since: datetime
    until: datetime | None


@dataclass
class Side:
    status: str
    used: float | None = None
    resets_at: str | None = None
    limit_resets_at: str | None = None
    pace_per_hour: float | None = None
    pace_hours: float | None = None
    pace_source: str | None = None
    projected_at_reset: float | None = None
    five_hour_used: float | None = None
    five_hour_resets_at: str | None = None
    five_hour_pace_per_hour: float | None = None
    five_hour_projected: float | None = None
    five_hour_saturated: bool | None = None
    note: str | None = None


def parse_time(value) -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    value = re.sub(
        r"^(\d{4}-\d{2}-\d{2}.\d{2}:\d{2}:\d{2})\.(\d+)(?=Z|[+-]|$)",
        lambda match: match[1] + "." + match[2][:6].ljust(6, "0"),
        value,
    )
    return datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value).astimezone(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def same_window(a: Sample, b: Sample) -> bool:
    return abs(a.resets_at - b.resets_at) <= RESET_JITTER


def claude_from_provider_usage(data, now) -> list[tuple[Sample | None, Sample | None]]:
    found = []
    for machine in data.get("machines") or []:
        for provider in machine.get("providers") or []:
            usage = provider.get("usage") or {}
            if provider.get("providerId") != "claude-code" or usage.get("status") != "ok":
                continue
            windows = usage.get("windows") or []
            weekly_win = next((w for w in windows if w.get("label") == "Weekly limit"), {})
            weekly = (
                Sample(now, float(weekly_win["usedPercent"]), parse_time(weekly_win["resetsAt"]))
                if weekly_win.get("usedPercent") is not None and weekly_win.get("resetsAt")
                else None
            )
            five_win = next(
                (w for w in windows if w.get("windowSeconds") == FIVE_HOUR_SECONDS or w.get("label") in CLAUDE_5H_LABELS),
                {},
            )
            five_hour = (
                Sample(now, float(five_win["usedPercent"]), parse_time(five_win["resetsAt"]))
                if five_win.get("usedPercent") is not None and five_win.get("resetsAt")
                else None
            )
            if weekly is not None or five_hour is not None:
                found.append((weekly, five_hour))
    return found


def claude_from_quotio(data, now) -> list[tuple[Sample | None, Sample | None]]:
    found = []
    providers = {account.get("id"): account.get("provider_id") for account in data.get("accounts") or []}
    for usage in data.get("usage") or []:
        if providers.get(usage.get("account_id")) != "claude":
            continue
        metrics = usage.get("metrics") or []
        weekly_metric = next((m for m in metrics if m.get("display_name") == "Weekly"), {})
        weekly_used = (weekly_metric.get("quota") or {}).get("used_percent")
        weekly = (
            Sample(now, float(weekly_used), parse_time(weekly_metric["resets_at"]))
            if weekly_used is not None and weekly_metric.get("resets_at")
            else None
        )
        five_metric = next(
            (m for m in metrics if m.get("window_seconds") == FIVE_HOUR_SECONDS or m.get("display_name") in QUOTIO_5H_NAMES),
            {},
        )
        five_used = (five_metric.get("quota") or {}).get("used_percent")
        five_hour = (
            Sample(now, float(five_used), parse_time(five_metric["resets_at"]))
            if five_used is not None and five_metric.get("resets_at")
            else None
        )
        if weekly is not None or five_hour is not None:
            found.append((weekly, five_hour))
    return found


def claude_reading(text: str, now) -> tuple[Sample | None, Sample | None, str | None]:
    if not text.strip():
        return None, None, None
    try:
        data = json.loads(text)
    except ValueError:
        return None, None, "Standard input is not lookup JSON. Run the lookup alone to see its output."
    found = claude_from_provider_usage(data, now) if "machines" in data else claude_from_quotio(data, now)
    if len(found) > 1:
        return None, None, f"The lookup returned {len(found)} claude accounts. Their readings are ignored."
    if not found:
        return None, None, None
    weekly, five_hour = found[0]
    return weekly, five_hour, None


def read_quotio_claude(now) -> tuple[Sample | None, Sample | None, str | None]:
    cli = next(filter(None, (shutil.which(os.path.expanduser(c)) for c in QUOTIO_CLI)), None)
    if cli is None:
        return None, None, "quotio-cli was not found, so claude has no reading"
    try:
        result = subprocess.run(
            [cli, "usage", "--provider", "claude", "--no-saved-accounts", "--format", "json"],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, None, f"quotio-cli failed with {type(error).__name__}, so claude has no reading"
    weekly, five_hour, _ = claude_reading(result.stdout, now)
    if weekly is None and five_hour is None:
        return None, None, f"quotio-cli exited {result.returncode} without a reading for claude"
    return weekly, five_hour, None


def _agy_bucket_sample(data, bucket_id: str, now) -> Sample | None:
    buckets = [
        bucket
        for group in ((data.get("command") or {}).get("data") or {}).get("groups") or []
        for bucket in group.get("buckets") or []
        if bucket.get("id") == bucket_id
    ]
    if len(buckets) != 1:
        return None
    bucket = buckets[0]
    if bucket.get("remaining_fraction") is None or not bucket.get("reset_time"):
        return None
    used = round(100 * (1 - float(bucket["remaining_fraction"])), 2)
    return Sample(now, used, parse_time(bucket["reset_time"]))


def gemini_from_agy(data, now) -> tuple[Sample | None, Sample | None]:
    return (
        _agy_bucket_sample(data, GEMINI_WEEKLY_BUCKET, now),
        _agy_bucket_sample(data, GEMINI_5H_BUCKET, now),
    )


def read_agy_gemini(now) -> tuple[Sample | None, Sample | None, str | None]:
    agy = shutil.which("agy")
    if agy is None:
        return None, None, "agy was not found, so gemini has no reading"
    try:
        result = subprocess.run([agy, "usage", "--json"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, None, f"agy usage failed with {type(error).__name__}, so gemini has no reading"
    try:
        weekly, five_hour = gemini_from_agy(json.loads(result.stdout), now)
    except (ValueError, AttributeError):
        weekly, five_hour = None, None
    if weekly is None:
        return None, five_hour, f"agy usage exited {result.returncode} without a {GEMINI_WEEKLY_BUCKET} reading"
    return weekly, five_hour, None


def history_samples(path: Path, now) -> tuple[dict[str, list[Sample]], str | None]:
    if not path.exists():
        return {}, "Quotio history store not found"
    try:
        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        return {}, f"Quotio history store could not be opened: {error}"
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version != HISTORY_SCHEMA:
            return {}, f"Quotio history schema version {version} is not supported"
        rows = connection.execute(
            "SELECT s.account, s.metadata, o.payload FROM history_series s "
            "JOIN history_observations o ON o.series = s.id WHERE s.metric = ?",
            (CLAUDE_HISTORY_METRIC,),
        ).fetchall()
    except sqlite3.Error as error:
        return {}, f"Quotio history store could not be read: {error}"
    finally:
        connection.close()
    accounts: dict[str, str] = {}
    samples: dict[str, list[Sample]] = {}
    for account, metadata, payload in rows:
        try:
            if json.loads(metadata).get("display_name") != "Weekly":
                continue
            observation = json.loads(payload)
        except ValueError:
            continue
        used = (observation.get("quota") or {}).get("used_percent")
        if used is None or not observation.get("fetched_at") or not observation.get("resets_at"):
            continue
        sample = Sample(parse_time(observation["fetched_at"]), float(used), parse_time(observation["resets_at"]))
        if now - KEEP <= sample.at <= now:
            key = accounts.setdefault(account, f"account-{len(accounts)}")
            samples.setdefault(key, []).append(sample)
    for series in samples.values():
        series.sort(key=lambda s: s.at)
    return samples, None


def state_path() -> Path:
    root = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(root) / "ramtoshiya" / "quota-samples.json"


def load_state(path: Path) -> tuple[dict[str, list[Sample]], dict[str, list[Sample]]]:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {side: [] for side in SIDES}, {side: [] for side in SIDES}
    weekly = {
        side: [Sample(parse_time(at), float(used), parse_time(resets)) for at, used, resets in raw.get(side, [])]
        for side in SIDES
    }
    raw_5h = raw.get("5h") if isinstance(raw.get("5h"), dict) else {}
    five_hour = {
        side: [Sample(parse_time(at), float(used), parse_time(resets)) for at, used, resets in raw_5h.get(side, [])]
        for side in SIDES
    }
    return weekly, five_hour


def save_state(path: Path, state: dict[str, list[Sample]], now,
               state_5h: dict[str, list[Sample]] | None = None) -> None:
    kept: dict = {
        side: [[iso(s.at), s.used, iso(s.resets_at)] for s in samples if s.at >= now - KEEP]
        for side, samples in state.items()
    }
    if state_5h:
        kept_5h = {
            side: [[iso(s.at), s.used, iso(s.resets_at)] for s in samples if s.at >= now - FIVE_HOUR_KEEP]
            for side, samples in state_5h.items()
            if any(s.at >= now - FIVE_HOUR_KEEP for s in samples)
        }
        if kept_5h:
            kept["5h"] = kept_5h
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(kept))
    temporary.replace(path)


def pick_account(by_account: dict[str, list[Sample]], current: Sample | None, now) -> tuple[list[Sample], str | None]:
    recent = {key: series for key, series in by_account.items() if series[-1].at >= now - LOOKBACK}
    if len(recent) > 1 and current is not None:
        recent = {
            key: series for key, series in recent.items()
            if same_window(series[-1], current) and abs(series[-1].used - current.used) <= ROUNDING
        }
    if len(recent) > 1:
        return [], "Quotio history has several accounts in use for this side"
    return next(iter(recent.values()), []), None


def current_window(samples: list[Sample]) -> list[Sample]:
    window = samples[-1:]
    for sample in reversed(samples[:-1]):
        if not same_window(sample, window[0]) or sample.used > window[0].used + ROUNDING:
            break
        window.insert(0, sample)
    return window


def recent_pace(samples: list[Sample], now) -> tuple[float, float] | None:
    recent = [s for s in current_window(samples) if s.at >= now - LOOKBACK]
    if len(recent) < 2 or recent[-1].at - recent[0].at < MIN_SPAN:
        return None
    hours = (recent[-1].at - recent[0].at).total_seconds() / 3600
    return max(0.0, recent[-1].used - recent[0].used) / hours, hours


def recovered(samples: list[Sample], reading: Sample, since: datetime) -> bool:
    if reading.at <= since:
        return False
    if reading.resets_at - WEEK > since:
        return True
    before = [s for s in samples if s.at <= since]
    return bool(before) and same_window(before[-1], reading) and reading.used < before[-1].used - ROUNDING


def _populate_weekly_pace(side: Side, reading: Sample, sources: list[tuple[str, list[Sample]]], now) -> float | None:
    if reading.used >= 100 or reading.resets_at <= now:
        return None
    for name, samples in sources:
        pace = recent_pace([s for s in samples if s.at < reading.at] + [reading], now)
        if pace is not None:
            break
    else:
        return None
    per_hour, hours = pace
    hours_left = (reading.resets_at - now).total_seconds() / 3600
    side.pace_per_hour, side.pace_hours, side.pace_source = round(per_hour, 2), round(hours, 1), name
    projected = reading.used + per_hour * hours_left
    side.projected_at_reset = round(projected, 1)
    return projected


def assess_five_hour(side: Side, reading: Sample | None, earlier: list[Sample], work_hours: float, now) -> None:
    if reading is None:
        return
    side.five_hour_used = reading.used
    side.five_hour_resets_at = iso(reading.resets_at)
    reset_in = reading.resets_at - now
    if reset_in <= WAIT_CUTOFF:
        side.five_hour_saturated = False
        return
    reset_in_hours = reset_in.total_seconds() / 3600
    window = [s for s in current_window([s for s in earlier if s.at < reading.at] + [reading])
              if s.at >= now - timedelta(hours=FIVE_HOUR_HOURS)]
    if len(window) >= 2 and window[-1].at - window[0].at >= MIN_FIVE_HOUR_SPAN:
        hours = (window[-1].at - window[0].at).total_seconds() / 3600
        pace = max(0.0, window[-1].used - window[0].used) / hours
    else:
        elapsed_hours = max(FIVE_HOUR_HOURS - reset_in_hours, MIN_FIVE_HOUR_ELAPSED_HOURS)
        pace = reading.used / elapsed_hours
    horizon = min(max(work_hours, 0.0), reset_in_hours)
    projected = reading.used + pace * horizon
    side.five_hour_pace_per_hour = round(pace, 2)
    side.five_hour_projected = round(projected, 1)
    side.five_hour_saturated = projected >= 100.0


def forecast(side_name: str, reading: Sample | None, sources: list[tuple[str, list[Sample]]],
             limit: Limit | None, now) -> Side:
    if limit is not None and limit.until is not None:
        side = Side(
            "limited", used=reading.used if reading else None,
            resets_at=iso(reading.resets_at) if reading else None, limit_resets_at=iso(limit.until),
            note=f"A usage limit was hit at {iso(limit.since)}. The error named its reset at {iso(limit.until)}",
        )
        if reading is not None:
            _populate_weekly_pace(side, reading, sources, now)
        return side
    if reading is None and limit is not None:
        return Side("limited", note=f"A usage limit was hit at {iso(limit.since)} and no reading since shows the quota renewed")
    if reading is None:
        return Side("no-reading", note="No current weekly reading")
    side = Side("unknown", used=reading.used, resets_at=iso(reading.resets_at))
    known = sorted((s for _, samples in sources for s in samples if s.at < reading.at), key=lambda s: s.at)
    if side_name == "gemini" and reading.used >= 100:
        side.status, side.note = "limited", "The weekly reading is at 100%"
        return side
    if limit is not None and not recovered(known, reading, limit.since):
        side.status = "limited"
        side.note = f"A usage limit was hit at {iso(limit.since)} and no reading since shows the quota renewed"
        return side
    if reading.used >= 100:
        side.note = "Claude's rounded weekly reading is at 100%. No active usage-limit error is recorded"
        return side
    if reading.resets_at <= now:
        side.note = "The reading's scheduled reset has passed"
        return side
    projected = _populate_weekly_pace(side, reading, sources, now)
    if projected is None:
        side.note = "No recent pace: fewer than 6 hours of samples from the current window in the last 24 hours"
        return side
    side.status = "runs-out" if projected >= 100 else "fits"
    return side


def _expected_weekly(side: Side) -> float | None:
    if side.projected_at_reset is not None:
        return side.projected_at_reset
    return side.used


def _over_budget_key(side: Side) -> tuple[float, float]:
    pace = side.pace_per_hour if side.pace_per_hour is not None else float("inf")
    return (side.used, pace)


def _pick_weekly(candidates: list[str], sides: dict[str, Side]) -> tuple[str, bool]:
    fitting = [s for s in candidates if _expected_weekly(sides[s]) < 100]
    if fitting:
        return min(fitting, key=lambda s: _expected_weekly(sides[s])), True
    return min(candidates, key=lambda s: _over_budget_key(sides[s])), False


def running_worker_route(current_side: str, limit_until: datetime, eligible: list[str],
                         sides: dict[str, Side], now) -> tuple[str, str, str] | None:
    if current_side not in eligible or limit_until <= now:
        return None
    if limit_until - now <= WAIT_CUTOFF:
        return (
            current_side,
            "wait",
            f"{current_side} resets within half an hour, so wait to keep the warm prompt cache",
        )
    opposites = [
        s for s in SIDES
        if s in eligible and s != current_side and sides[s].status != "limited" and sides[s].used is not None
    ]
    if not opposites:
        return (
            current_side,
            "wait",
            f"No eligible alternate side has confirmed capacity, so wait for {current_side} to reset",
        )
    opp, opp_fits = _pick_weekly(opposites, sides)
    cur_expected = _expected_weekly(sides[current_side])
    if opp_fits:
        return (
            opp,
            "handoff",
            f"{current_side} takes longer than half an hour to reset and {opp} has weekly room, so hand off to {opp}",
        )
    if cur_expected is not None and cur_expected < 100:
        return (
            current_side,
            "wait",
            f"{current_side} has weekly room while {opp} projects to run out, so wait for {current_side} to reset",
        )
    if sides[current_side].used is not None and _over_budget_key(sides[current_side]) <= _over_budget_key(sides[opp]):
        return (
            current_side,
            "wait",
            f"Both sides project to run out this week and {current_side} has more weekly quota remaining, so wait for {current_side} to reset",
        )
    return (
        opp,
        "handoff",
        f"Both sides project to run out this week and {opp} has more weekly quota remaining, so hand off to {opp}",
    )


def roomiest(eligible: list[str], sides: dict[str, Side]):
    observed = [s for s in SIDES if s in eligible and sides[s].status != "limited" and sides[s].used is not None]
    if not any(sides[s].used is not None or sides[s].status == "limited" for s in eligible):
        target = "claude" if "claude" in eligible else eligible[0]
        return target, f"No eligible side has a reading, so the lookup failed. Report it and use {target}"
    if not observed:
        return None, ("No eligible side has a usable current reading without an active limit. "
                      "Report the outage and the scheduled resets")

    unsaturated = [s for s in observed if not sides[s].five_hour_saturated]
    pool = unsaturated if unsaturated else observed
    target, fits = _pick_weekly(pool, sides)
    if unsaturated and len(unsaturated) < len(observed):
        return target, f"{target} has room while the other eligible side projects to hit its five-hour limit"
    if not unsaturated:
        if fits:
            return target, f"{target} has the most room at its weekly reset while eligible sides project to hit their five-hour limit"
        return target, f"{target} has the most weekly quota remaining while eligible sides project to hit their five-hour limit"
    if fits:
        return target, f"{target} has the most room at its reset"
    return target, f"{target} has the most weekly quota remaining"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Pick the side for workers from weekly and five-hour quota use.")
    parser.add_argument("--eligible", required=True)
    parser.add_argument("--limited", action="append", default=[], metavar="SIDE=TIME[/RESET]")
    parser.add_argument("--current-side", choices=SIDES, help="side of a running worker stopped by a five-hour limit")
    parser.add_argument("--work-hours", type=float, default=DEFAULT_WORK_HOURS,
                        help="expected work horizon in hours for the cold-start five-hour pace gate")
    parser.add_argument("--detail", action="store_true", help="print each side's reading and forecast")
    args = parser.parse_args(argv)
    if args.work_hours < 0:
        parser.error("--work-hours must be non-negative")
    eligible = [s for s in args.eligible.split(",") if s]
    if not eligible or any(s not in SIDES for s in eligible):
        parser.error("--eligible takes claude, gemini, or both, separated by a comma")
    now = datetime.now(timezone.utc)
    limited = {}
    for item in args.limited:
        side, _, times = item.partition("=")
        if side not in SIDES:
            parser.error("--limited takes SIDE=TIME or SIDE=TIME/RESET")
        since, _, until = times.partition("/")
        limit = Limit(parse_time(since), parse_time(until) if until else None)
        if limit.until is None or limit.until > now:
            limited[side] = limit

    notes = []
    readings: dict[str, Sample] = {}
    readings_5h: dict[str, Sample] = {}
    claude, claude_5h, note = claude_reading("" if sys.stdin.isatty() else sys.stdin.read(), now)
    if note:
        notes.append(note)
    if claude is None and "claude" in eligible:
        claude, quotio_5h, note = read_quotio_claude(now)
        if note:
            notes.append(note)
        if claude_5h is None:
            claude_5h = quotio_5h
    if claude is not None:
        readings["claude"] = claude
    if claude_5h is not None:
        readings_5h["claude"] = claude_5h
    if "gemini" in eligible:
        gemini, gemini_5h, note = read_agy_gemini(now)
        if note:
            notes.append(note)
        if gemini is not None:
            readings["gemini"] = gemini
        if gemini_5h is not None:
            readings_5h["gemini"] = gemini_5h

    history, history_note = history_samples(
        Path.home() / "Library/Application Support/quotio/accounts.history/quota.sqlite", now
    )
    if history_note and "claude" in eligible:
        notes.append(history_note)
    claude_series, account_note = pick_account(history, readings.get("claude"), now)
    if account_note:
        notes.append(account_note)
    path = state_path()
    state, state_5h = load_state(path)

    sides = {}
    for side in SIDES:
        current = readings.get(side)
        sources = [("quotio history", claude_series if side == "claude" else []), ("samples from earlier runs", state[side])]
        sides[side] = forecast(side, current, sources, limited.get(side), now)
        current_5h = readings_5h.get(side)
        assess_five_hour(sides[side], current_5h, state_5h[side], args.work_hours, now)
        if current:
            state[side].append(current)
        if current_5h:
            state_5h[side].append(current_5h)
    if readings or readings_5h:
        save_state(path, state, now, state_5h)

    route_action = None
    active_limit = limited.get(args.current_side) if args.current_side else None
    running_decision = (
        running_worker_route(args.current_side, active_limit.until, eligible, sides, now)
        if args.current_side and active_limit and active_limit.until is not None
        else None
    )
    if running_decision is not None:
        target, route_action, why = running_decision
    else:
        target, why = roomiest(eligible, sides)
    route: dict = {"side": target, "why": why}
    if route_action is not None:
        route["action"] = route_action
    report: dict = {"route": route}
    if target is None or any(sides[s].status == "limited" for s in eligible):
        report["resets"] = {
            s: sides[s].limit_resets_at or sides[s].resets_at or "unknown, no current reading" for s in eligible
        }
    if args.detail:
        report["sides"] = {k: asdict(v) for k, v in sides.items()}
    if notes:
        report["notes"] = notes
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
