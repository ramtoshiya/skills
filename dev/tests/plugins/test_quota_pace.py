import json
import os
import pty
import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "plugins/ramtoshiya/skills/worker-routing/scripts/quota-pace.py"
AGY_FIXTURE = Path(__file__).resolve().parent / "fixtures/agy-usage.json"
CLAUDE_METRIC = "895bb5f0186a2900bda8665dac046ba0cca7c482d5a59b80f3f02405b7da3aec"
NOW = datetime.now(timezone.utc)

FAKE_AGY = """#!/usr/bin/env python3
import os, sys
with open(os.environ["FAKE_AGY_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if not os.path.exists(os.environ["FAKE_AGY_RESPONSE"]):
    sys.exit(1)
print(open(os.environ["FAKE_AGY_RESPONSE"]).read())
"""

FAKE_QUOTIO = """#!/usr/bin/env python3
import os, sys
if not os.path.exists(os.environ["FAKE_QUOTIO_RESPONSE"]):
    sys.exit(1)
print(open(os.environ["FAKE_QUOTIO_RESPONSE"]).read())
"""


def iso(value):
    return value.isoformat().replace("+00:00", "Z")


def ago(hours):
    return NOW - timedelta(hours=hours)


def later(hours):
    return NOW + timedelta(hours=hours)


def claude_usage(used, resets, five_hour=None):
    windows = [
        {"label": "Weekly limit", "usedPercent": used, "resetsAt": iso(resets)},
        {"label": "Weekly · Fable", "usedPercent": 1, "resetsAt": iso(resets)},
    ]
    if five_hour is not None:
        fh_used, fh_resets = five_hour[:2]
        fh_label = five_hour[2] if len(five_hour) > 2 else "5-hour limit"
        fh_window = {"label": fh_label, "usedPercent": fh_used, "resetsAt": iso(fh_resets)}
        if len(five_hour) > 3 and five_hour[3] is not None:
            fh_window["windowSeconds"] = five_hour[3]
        windows.append(fh_window)
    return json.dumps({"machines": [{"id": "host", "providers": [{
        "providerId": "claude-code",
        "usage": {"status": "ok", "accountEmail": "person@example.com", "windows": windows},
    }]}]})


def agy_usage(used, resets, five_hour=None):
    data = json.loads(AGY_FIXTURE.read_text())
    for group in data["command"]["data"]["groups"]:
        for bucket in group["buckets"]:
            if bucket["id"] == "gemini-weekly":
                bucket["remaining_fraction"] = 1 - used / 100
                bucket["reset_time"] = iso(resets)
            elif bucket["id"] == "gemini-5h" and five_hour is not None:
                fh_used, fh_resets = five_hour
                bucket["remaining_fraction"] = 1 - fh_used / 100
                bucket["reset_time"] = iso(fh_resets)
    data["email"] = "person@example.com"
    return json.dumps(data)


class QuotaPaceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.home = self.tmp / "home"
        self.store = self.home / "Library/Application Support/quotio/accounts.history/quota.sqlite"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for name, text in (("agy", FAKE_AGY), ("quotio-cli", FAKE_QUOTIO)):
            (bin_dir / name).write_text(text)
            (bin_dir / name).chmod(0o755)
        self.quotio_response = self.tmp / "quotio.json"
        self.agy_response = self.tmp / "agy.json"
        self.agy_log = self.tmp / "agy.log"
        self.state = self.tmp / "state/ramtoshiya/quota-samples.json"
        self.env = {
            **os.environ, "HOME": str(self.home), "XDG_STATE_HOME": str(self.tmp / "state"),
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "FAKE_AGY_RESPONSE": str(self.agy_response), "FAKE_AGY_LOG": str(self.agy_log),
            "FAKE_QUOTIO_RESPONSE": str(self.quotio_response),
        }
        self.series = 0

    def gemini(self, used, resets, five_hour=None):
        self.agy_response.write_text(agy_usage(used, resets, five_hour=five_hour))

    def history(self, resets_at, used_by_hours_ago, account="account-one"):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.store)
        connection.executescript(
            "PRAGMA user_version = 2;"
            "CREATE TABLE IF NOT EXISTS history_series (id TEXT PRIMARY KEY, host TEXT NOT NULL, account TEXT NOT NULL,"
            " epoch TEXT NOT NULL, metric TEXT NOT NULL, metadata TEXT NOT NULL, UNIQUE(host, account, epoch, metric));"
            "CREATE TABLE IF NOT EXISTS history_observations (sequence INTEGER PRIMARY KEY, series TEXT NOT NULL,"
            " at INTEGER NOT NULL, payload TEXT NOT NULL, UNIQUE(series, at));"
        )
        self.series += 1
        series = f"series-{self.series}"
        connection.execute(
            "INSERT INTO history_series VALUES (?, 'host', ?, ?, ?, ?)",
            (series, account, f"epoch-{self.series}", CLAUDE_METRIC, json.dumps({"display_name": "Weekly"})),
        )
        for hours, used in used_by_hours_ago.items():
            at = ago(hours)
            payload = {"fetched_at": iso(at), "resets_at": iso(resets_at), "quota": {"used_percent": used}}
            connection.execute(
                "INSERT INTO history_observations (series, at, payload) VALUES (?, ?, ?)",
                (series, int(at.timestamp() * 1e9), json.dumps(payload)),
            )
        connection.commit()
        connection.close()

    def saved(self, five_hour=None, **sides):
        self.state.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            side: [[iso(ago(hours)), used, iso(resets)] for hours, used, resets in samples]
            for side, samples in sides.items()
        }
        if five_hour:
            payload["5h"] = {
                side: [[iso(ago(hours)), used, iso(resets)] for hours, used, resets in samples]
                for side, samples in five_hour.items()
            }
        self.state.write_text(json.dumps(payload))

    def run_pace(self, usage, *args, detail=True):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args, *(["--detail"] if detail else [])], input=usage, env=self.env,
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("person@example.com", result.stdout)
        return json.loads(result.stdout)

    def assertNear(self, text, expected):
        self.assertLess(abs(datetime.fromisoformat(text) - expected), timedelta(minutes=1))

    def agy_calls(self):
        return self.agy_log.read_text().splitlines() if self.agy_log.exists() else []

    def test_real_agy_output_gives_the_gemini_weekly_bucket(self):
        self.agy_response.write_text(AGY_FIXTURE.read_text())
        report = self.run_pace("", "--eligible", "gemini")
        gemini = report["sides"]["gemini"]
        self.assertAlmostEqual(gemini["used"], 1.5, delta=0.01)
        self.assertEqual(gemini["resets_at"], "2026-12-26T02:29:56Z")
        self.assertEqual(self.agy_calls(), ["usage --json"])

    def test_projected_runout_moves_new_work_to_the_side_with_room(self):
        self.history(later(48), {23.5: 27, 12: 51, 0.1: 75})
        self.saved(gemini=[(23.5, 20, later(48))])
        self.gemini(22, later(48))
        report = self.run_pace(claude_usage(75, later(48)), "--eligible", "claude,gemini")
        self.assertEqual(report["sides"]["claude"]["status"], "runs-out")
        self.assertEqual(report["sides"]["gemini"]["status"], "fits")
        self.assertEqual(report["route"]["side"], "gemini")

    def test_work_goes_to_claude_when_gemini_runs_out_sooner(self):
        self.history(later(48), {23.5: 20, 0.1: 40})
        self.saved(gemini=[(23.5, 30, later(48))])
        self.gemini(78, later(48))
        report = self.run_pace(claude_usage(40, later(48)), "--eligible", "claude,gemini")
        self.assertEqual(report["route"]["side"], "claude")

    def test_both_running_out_picks_the_lower_projection(self):
        self.history(later(48), {23.5: 27, 0.1: 75})
        self.saved(gemini=[(23.5, 40, later(48))])
        self.gemini(64, later(48))
        report = self.run_pace(claude_usage(75, later(48)), "--eligible", "claude,gemini")
        self.assertEqual([report["sides"][s]["status"] for s in ("claude", "gemini")], ["runs-out", "runs-out"])
        self.assertEqual(report["route"]["side"], "gemini")

    def test_both_running_out_picks_the_side_with_more_remaining_quota(self):
        claude_reset = later(126.8)
        gemini_reset = later(160.2)
        self.history(claude_reset, {17.7: 35.13, 0.01: 90.0})
        self.saved(gemini=[(7.1, 1.69, gemini_reset)])
        self.gemini(32.29, gemini_reset, five_hour=(29.22, later(3)))
        report = self.run_pace(claude_usage(90.0, claude_reset), "--eligible", "claude,gemini")
        claude = report["sides"]["claude"]
        gemini = report["sides"]["gemini"]
        self.assertEqual(claude["status"], "runs-out")
        self.assertEqual(gemini["status"], "runs-out")
        self.assertGreater(gemini["projected_at_reset"], claude["projected_at_reset"])
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

        running = self.run_pace(
            claude_usage(90.0, claude_reset), "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(running["route"]["side"], "gemini")
        self.assertEqual(running["route"]["action"], "wait")
        self.assertNotRegex(running["route"]["why"], r"[0-9]")

    def test_both_running_out_prefers_remaining_quota_over_short_burst_pace(self):
        self.history(later(48), {20: 80, 0.01: 90})
        self.saved(gemini=[(7, 0, later(160))])
        self.gemini(32, later(160))
        report = self.run_pace(claude_usage(90, later(48)), "--eligible", "claude,gemini")
        self.assertEqual([report["sides"][s]["status"] for s in ("claude", "gemini")], ["runs-out", "runs-out"])
        self.assertEqual(report["route"]["side"], "gemini")

    def test_both_running_out_breaks_remaining_quota_ties_by_slower_pace(self):
        self.history(later(48), {20: 30, 0.01: 60})
        self.saved(gemini=[(10, 15, later(48))])
        self.gemini(60, later(48))
        report = self.run_pace(claude_usage(60, later(48)), "--eligible", "claude,gemini")
        self.assertEqual([report["sides"][s]["status"] for s in ("claude", "gemini")], ["runs-out", "runs-out"])
        self.assertEqual(report["route"]["side"], "claude")

    def test_claude_rounded_100_loses_to_runs_out_gemini_with_room(self):
        self.saved(gemini=[(7.1, 1.69, later(160))])
        self.gemini(32.29, later(160))
        report = self.run_pace(claude_usage(100, later(126)), "--eligible", "claude,gemini")
        self.assertEqual(report["sides"]["claude"]["status"], "unknown")
        self.assertEqual(report["sides"]["gemini"]["status"], "runs-out")
        self.assertEqual(report["route"]["side"], "gemini")

    def test_default_report_names_the_side_without_figures(self):
        self.history(later(48), {23.5: 27, 0.1: 75})
        self.gemini(64, later(48))
        report = self.run_pace(claude_usage(75, later(48)), "--eligible", "claude,gemini", detail=False)
        self.assertEqual([key for key in report if key != "notes"], ["route"])
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

    def test_a_cold_start_picks_the_lower_reading(self):
        self.gemini(95, later(50))
        report = self.run_pace(claude_usage(10, later(50)), "--eligible", "claude,gemini")
        self.assertEqual(report["sides"]["gemini"]["status"], "unknown")
        self.assertEqual(report["route"]["side"], "claude")

    def test_a_side_with_unknown_pace_is_compared_by_its_reading(self):
        self.history(later(48), {23.5: 27, 0.1: 75})
        self.gemini(5, later(48))
        report = self.run_pace(claude_usage(75, later(48)), "--eligible", "claude,gemini")
        self.assertEqual(report["route"]["side"], "gemini")

    def test_gemini_pace_uses_readings_kept_from_earlier_runs(self):
        self.saved(gemini=[(8, 70, later(50))], claude=[])
        self.gemini(86, later(50))
        report = self.run_pace(claude_usage(10, later(50)), "--eligible", "claude,gemini")
        gemini = report["sides"]["gemini"]
        self.assertEqual(gemini["pace_source"], "samples from earlier runs")
        self.assertAlmostEqual(gemini["pace_per_hour"], 2.0, delta=0.01)
        self.assertEqual(gemini["status"], "runs-out")
        saved = json.loads(self.state.read_text())
        self.assertEqual([round(used) for _, used, _ in saved["gemini"]], [70, 86])
        self.assertEqual([used for _, used, _ in saved["claude"]], [10])

    def test_urgent_work_runs_on_claude_while_gemini_has_more_room(self):
        self.gemini(5, later(50))
        report = self.run_pace(claude_usage(90, later(50)), "--eligible", "claude")
        self.assertEqual(report["route"]["side"], "claude")
        self.assertEqual(self.agy_calls(), [])

    def test_urgent_work_waits_while_claude_is_limited(self):
        self.gemini(5, later(50))
        report = self.run_pace(claude_usage(100, later(50)), "--eligible", "claude",
                               "--limited", f"claude={iso(ago(0.5))}", detail=False)
        self.assertIsNone(report["route"]["side"])
        self.assertEqual(list(report["resets"]), ["claude"])
        self.assertNear(report["resets"]["claude"], later(50))

    def test_a_cross_model_seat_runs_on_the_opposite_side_whatever_the_pace(self):
        self.gemini(80, later(50))
        report = self.run_pace(claude_usage(10, later(50)), "--eligible", "gemini")
        self.assertEqual(report["route"]["side"], "gemini")

    def test_a_cross_model_seat_is_blocked_while_the_opposite_side_is_limited(self):
        self.gemini(30, later(50))
        report = self.run_pace(claude_usage(10, later(50)), "--eligible", "gemini",
                               "--limited", f"gemini={iso(ago(0.5))}", detail=False)
        self.assertIsNone(report["route"]["side"])
        self.assertEqual(list(report["resets"]), ["gemini"])

    def test_a_cross_model_seat_without_a_gemini_reading_tries_gemini(self):
        report = self.run_pace(claude_usage(10, later(50)), "--eligible", "gemini")
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertIn("the lookup failed", report["route"]["why"])
        self.assertIn("agy usage exited 1 without a gemini-weekly reading", report["notes"])

    def test_lookup_failure_falls_back_to_claude(self):
        report = self.run_pace("Error: RPC unavailable", "--eligible", "claude,gemini")
        self.assertEqual(report["route"]["side"], "claude")
        self.assertEqual(report["sides"]["gemini"]["status"], "no-reading")

    def test_gemini_at_100_percent_is_limited(self):
        self.gemini(100, later(30))
        report = self.run_pace(claude_usage(50, later(90)), "--eligible", "claude,gemini")
        self.assertEqual(report["sides"]["gemini"]["status"], "limited")
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNear(report["resets"]["gemini"], later(30))

    def test_claude_at_displayed_100_remains_eligible_without_a_limit_error(self):
        report = self.run_pace(claude_usage(100, later(48)), "--eligible", "claude")
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNotIn("resets", report)

    def test_limit_error_keeps_a_side_off_until_its_quota_renews(self):
        since = iso(ago(0.5))
        self.saved(gemini=[(10, 90, later(40)), (1, 97, later(40))])
        self.gemini(97, later(40))
        args = ("--eligible", "claude,gemini", "--limited", f"gemini={since}")
        report = self.run_pace(claude_usage(60, later(48)), *args)
        self.assertEqual(report["sides"]["gemini"]["status"], "limited")
        self.assertEqual(report["route"]["side"], "claude")
        self.gemini(0, later(168))
        renewed = self.run_pace(claude_usage(60, later(48)), *args)
        self.assertEqual(renewed["route"]["side"], "gemini")

    def test_a_shorter_limit_holds_until_the_reset_time_the_error_named(self):
        self.gemini(10, later(90))
        usage = claude_usage(30, later(40))
        held = self.run_pace(usage, "--eligible", "claude,gemini",
                             "--limited", f"gemini={iso(ago(1))}/{iso(later(2))}")
        self.assertEqual(held["sides"]["gemini"]["status"], "limited")
        self.assertEqual(held["route"]["side"], "claude")
        self.assertNear(held["resets"]["gemini"], later(2))
        reopened = self.run_pace(usage, "--eligible", "claude,gemini",
                                 "--limited", f"gemini={iso(ago(5))}/{iso(ago(0.1))}")
        self.assertEqual(reopened["route"]["side"], "gemini")

    def test_claude_reset_on_the_same_schedule_counts_as_renewal(self):
        reset = later(40)
        self.history(reset, {10: 90, 1: 99})
        report = self.run_pace(claude_usage(0, reset), "--eligible", "claude",
                               "--limited", f"claude={iso(ago(0.5))}")
        self.assertEqual(report["route"]["side"], "claude")

    def test_limit_errors_without_readings_keep_both_sides_off(self):
        since = iso(ago(0.5))
        report = self.run_pace("", "--eligible", "claude,gemini",
                               "--limited", f"gemini={since}", "--limited", f"claude={since}")
        self.assertIsNone(report["route"]["side"])
        self.assertEqual(report["resets"], {"claude": "unknown, no current reading",
                                            "gemini": "unknown, no current reading"})

    def test_limit_error_without_an_alternate_reading_leaves_the_role_blocked(self):
        self.gemini(97, later(40))
        report = self.run_pace("", "--eligible", "claude,gemini", "--limited", f"gemini={iso(ago(0.5))}")
        self.assertEqual(report["sides"]["claude"]["status"], "no-reading")
        self.assertIsNone(report["route"]["side"])

    def test_a_saved_sample_is_not_a_current_reading_after_a_limit(self):
        self.saved(claude=[(0.1, 32, later(90))], gemini=[])
        self.gemini(100, later(30))
        report = self.run_pace("", "--eligible", "claude,gemini")
        self.assertIsNone(report["route"]["side"])

    def test_quotio_cli_supplies_a_missing_claude_reading(self):
        self.quotio_response.write_text(json.dumps({
            "accounts": [{"id": "raw-id-q", "provider_id": "claude", "email": "person@example.com"}],
            "usage": [{"account_id": "raw-id-q", "metrics": [
                {"display_name": "Weekly", "quota": {"used_percent": 40}, "resets_at": iso(later(90))},
            ]}],
        }))
        self.gemini(97, later(40))
        report = self.run_pace("", "--eligible", "claude,gemini", "--limited", f"gemini={iso(ago(0.5))}")
        self.assertEqual(report["sides"]["claude"]["used"], 40)
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNotIn("raw-id-q", json.dumps(report))

    def test_pace_starts_at_a_scheduled_reset(self):
        self.history(ago(10), {20: 80, 11: 90})
        self.history(later(158), {9: 0, 0.1: 9})
        claude = self.run_pace(claude_usage(9, later(158)), "--eligible", "claude")["sides"]["claude"]
        self.assertAlmostEqual(claude["pace_hours"], 9, delta=0.2)
        self.assertAlmostEqual(claude["pace_per_hour"], 1.0, delta=0.05)

    def test_pace_starts_at_a_counter_drop_within_the_same_schedule(self):
        reset = later(100)
        self.history(reset, {20: 60, 10: 70, 8: 0, 0.1: 4})
        claude = self.run_pace(claude_usage(4, reset), "--eligible", "claude")["sides"]["claude"]
        self.assertAlmostEqual(claude["pace_hours"], 8, delta=0.2)
        self.assertAlmostEqual(claude["pace_per_hour"], 0.5, delta=0.02)

    def test_reset_jitter_keeps_one_window(self):
        reset = later(100)
        for h in range(20):
            self.history(reset + timedelta(microseconds=(h % 2) * 900000), {20 - h: 10 + h})
        report = self.run_pace(claude_usage(30, reset), "--eligible", "claude")
        self.assertAlmostEqual(report["sides"]["claude"]["pace_hours"], 20, delta=0.2)

    def test_two_active_accounts_use_the_one_that_matches_the_reading(self):
        reset = later(60)
        self.history(reset, {12: 10, 0.1: 22}, account="raw-id-a")
        self.history(later(20), {12: 40, 0.1: 80}, account="raw-id-b")
        report = self.run_pace(claude_usage(22, reset), "--eligible", "claude")
        self.assertEqual(report["sides"]["claude"]["pace_per_hour"], 1.0)
        for private in ("raw-id-a", "raw-id-b"):
            self.assertNotIn(private, json.dumps(report))

    def test_ambiguous_accounts_give_no_pace(self):
        reset = later(60)
        self.history(reset, {12: 10, 0.1: 22}, account="raw-id-a")
        self.history(reset, {12: 10, 0.1: 22}, account="raw-id-b")
        report = self.run_pace(claude_usage(22, reset), "--eligible", "claude")
        self.assertEqual(report["sides"]["claude"]["status"], "unknown")
        self.assertIn("Quotio history has several accounts in use for this side", report["notes"])

    def test_unsupported_history_schema_is_reported_and_skipped(self):
        self.history(later(60), {12: 10, 0.1: 22})
        connection = sqlite3.connect(self.store)
        connection.execute("PRAGMA user_version = 3")
        connection.close()
        report = self.run_pace(claude_usage(22, later(60)), "--eligible", "claude")
        self.assertEqual(report["sides"]["claude"]["status"], "unknown")
        self.assertIn("Quotio history schema version 3 is not supported", report["notes"])

    def test_timestamp_precision_and_invalid_values(self):
        parse_time = runpy.run_path(str(SCRIPT))["parse_time"]
        for text, microsecond in ((".1", 100000), (".97185", 971850), (".123456789", 123456)):
            with self.subTest(fraction=text):
                self.assertEqual(parse_time(f"2026-11-26T17:00:00{text}Z").microsecond, microsecond)
        self.assertEqual(parse_time(0), datetime(1970, 1, 1, tzinfo=timezone.utc))
        for text in ("2026-11-26T17:00:00.12345xZ", "2026-11-26T17:00:00.12345+garbage"):
            with self.subTest(invalid=text), self.assertRaises(ValueError):
                parse_time(text)


    def test_tty_stdin_is_treated_as_empty_instead_of_blocking(self):
        self.gemini(20, later(48))
        master, slave = pty.openpty()
        try:
            result = subprocess.run(
                [sys.executable, str(SCRIPT), "--eligible", "gemini"],
                stdin=slave, env=self.env, capture_output=True, text=True, timeout=5,
            )
        finally:
            os.close(slave)
            os.close(master)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["route"]["side"], "gemini")

    def test_real_agy_output_gives_the_gemini_5h_bucket(self):
        self.agy_response.write_text(AGY_FIXTURE.read_text())
        report = self.run_pace("", "--eligible", "gemini")
        gemini = report["sides"]["gemini"]
        self.assertAlmostEqual(gemini["five_hour_used"], 4.98, delta=0.01)
        self.assertEqual(gemini["five_hour_resets_at"], "2026-12-19T07:29:56Z")

    def test_claude_5h_window_parsing_from_provider_usage(self):
        fh_reset = later(2)
        cases = (
            ("5-hour limit", None),
            ("Session limit", None),
            ("Session", None),
            ("Custom burst", 18000),
        )
        for label, window_seconds in cases:
            with self.subTest(label=label, window_seconds=window_seconds):
                usage = claude_usage(20, later(60), five_hour=(42, fh_reset, label, window_seconds))
                report = self.run_pace(usage, "--eligible", "claude")
                claude = report["sides"]["claude"]
                self.assertEqual(claude["five_hour_used"], 42)
                self.assertNear(claude["five_hour_resets_at"], fh_reset)
        absent = self.run_pace(claude_usage(20, later(60)), "--eligible", "claude")
        self.assertIsNone(absent["sides"]["claude"]["five_hour_used"])
        self.assertIsNone(absent["sides"]["claude"]["five_hour_saturated"])

    def test_claude_5h_window_parsing_from_quotio_cli(self):
        fh_reset = later(3)
        cases = (
            ({"display_name": "Session", "quota": {"used_percent": 31}, "resets_at": iso(fh_reset)}, 31),
            ({"display_name": "5h", "quota": {"used_percent": 52}, "resets_at": iso(fh_reset)}, 52),
            ({"display_name": "5-hour", "quota": {"used_percent": 63}, "resets_at": iso(fh_reset)}, 63),
            ({"display_name": "Other", "window_seconds": 18000, "quota": {"used_percent": 74}, "resets_at": iso(fh_reset)}, 74),
        )
        for metric, expected_used in cases:
            with self.subTest(metric=metric["display_name"]):
                self.quotio_response.write_text(json.dumps({
                    "accounts": [{"id": "raw-id-q", "provider_id": "claude"}],
                    "usage": [{"account_id": "raw-id-q", "metrics": [
                        {"display_name": "Weekly", "quota": {"used_percent": 25}, "resets_at": iso(later(80))},
                        metric,
                    ]}],
                }))
                report = self.run_pace("", "--eligible", "claude")
                claude = report["sides"]["claude"]
                self.assertEqual(claude["five_hour_used"], expected_used)
                self.assertNear(claude["five_hour_resets_at"], fh_reset)
        self.quotio_response.write_text(json.dumps({
            "accounts": [{"id": "raw-id-q", "provider_id": "claude"}],
            "usage": [{"account_id": "raw-id-q", "metrics": [
                {"display_name": "Weekly", "quota": {"used_percent": 25}, "resets_at": iso(later(80))},
            ]}],
        }))
        absent = self.run_pace("", "--eligible", "claude")
        self.assertIsNone(absent["sides"]["claude"]["five_hour_used"])

    def test_s6_cold_start_5h_saturation_detours_bidirectionally(self):
        self.gemini(10, later(90), five_hour=(88, later(2)))
        usage = claude_usage(40, later(90), five_hour=(20, later(4)))
        report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertTrue(report["sides"]["gemini"]["five_hour_saturated"])
        self.assertFalse(report["sides"]["claude"]["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

        self.gemini(40, later(90), five_hour=(20, later(4)))
        usage = claude_usage(10, later(90), five_hour=(88, later(2)))
        report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertTrue(report["sides"]["claude"]["five_hour_saturated"])
        self.assertFalse(report["sides"]["gemini"]["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "gemini")

    def test_s6_low_5h_pace_stays_and_work_hours_overrides_horizon(self):
        self.gemini(10, later(90), five_hour=(70, later(2)))
        usage = claude_usage(40, later(90), five_hour=(20, later(4)))
        default_report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertFalse(default_report["sides"]["gemini"]["five_hour_saturated"])
        self.assertEqual(default_report["route"]["side"], "gemini")

        long_report = self.run_pace(usage, "--eligible", "claude,gemini", "--work-hours", "1.5")
        self.assertTrue(long_report["sides"]["gemini"]["five_hour_saturated"])
        self.assertEqual(long_report["route"]["side"], "claude")

    def test_s6_recent_5h_samples_override_elapsed_estimate(self):
        fh_reset = later(2)
        self.saved(five_hour={"gemini": [(1.0, 20, fh_reset)]})
        self.gemini(10, later(90), five_hour=(80, fh_reset))
        report = self.run_pace(claude_usage(40, later(90), five_hour=(10, later(4))), "--eligible", "claude,gemini")
        gemini = report["sides"]["gemini"]
        self.assertAlmostEqual(gemini["five_hour_pace_per_hour"], 60.0, delta=1.0)
        self.assertTrue(gemini["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "claude")

    def test_s6_all_5h_saturated_falls_back_to_roomiest_weekly_side(self):
        self.gemini(20, later(90), five_hour=(90, later(2)))
        usage = claude_usage(50, later(90), five_hour=(90, later(2)))
        report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertTrue(report["sides"]["gemini"]["five_hour_saturated"])
        self.assertTrue(report["sides"]["claude"]["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

        single = self.run_pace("", "--eligible", "gemini")
        self.assertEqual(single["route"]["side"], "gemini")

    def test_s7_high_5h_resetting_within_30m_does_not_detour(self):
        self.gemini(10, later(90), five_hour=(95, later(0.4)))
        usage = claude_usage(40, later(90), five_hour=(10, later(4)))
        report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertFalse(report["sides"]["gemini"]["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "gemini")

        self.gemini(40, later(90), five_hour=(10, later(4)))
        usage = claude_usage(10, later(90), five_hour=(95, later(0.4)))
        report = self.run_pace(usage, "--eligible", "claude,gemini")
        self.assertFalse(report["sides"]["claude"]["five_hour_saturated"])
        self.assertEqual(report["route"]["side"], "claude")

    def test_s1_s3_running_worker_waits_when_5h_reset_is_within_30m(self):
        self.gemini(20, later(90))
        usage = claude_usage(20, later(90))
        for current, other in (("gemini", "claude"), ("claude", "gemini")):
            with self.subTest(current=current):
                report = self.run_pace(
                    usage, "--eligible", "claude,gemini",
                    "--current-side", current,
                    "--limited", f"{current}={iso(ago(0.1))}/{iso(later(0.4))}",
                    detail=False,
                )
                self.assertEqual(report["route"]["side"], current)
                self.assertEqual(report["route"]["action"], "wait")
                self.assertNotRegex(report["route"]["why"], r"[0-9]")
                self.assertIn(current, report["resets"])
                self.assertIn(other, report["resets"])

    def test_s2_s3_running_worker_hands_off_when_reset_over_30m_and_opposite_fits(self):
        self.saved(gemini=[(23.5, 20, later(48))])
        self.gemini(30, later(48))
        self.history(later(48), {23.5: 10, 0.1: 20})
        for current, opp in (("gemini", "claude"), ("claude", "gemini")):
            with self.subTest(current=current):
                report = self.run_pace(
                    claude_usage(20, later(48)), "--eligible", "claude,gemini",
                    "--current-side", current,
                    "--limited", f"{current}={iso(ago(0.1))}/{iso(later(2))}",
                    detail=False,
                )
                self.assertEqual(report["route"]["side"], opp)
                self.assertEqual(report["route"]["action"], "handoff")
                self.assertNotRegex(report["route"]["why"], r"[0-9]")

    def test_s4_current_fits_opposite_runs_out_waits_on_current(self):
        self.saved(gemini=[(23.5, 20, later(48))])
        self.gemini(30, later(48))
        self.history(later(48), {23.5: 27, 0.1: 75})
        report = self.run_pace(
            claude_usage(75, later(48)), "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(report["sides"]["claude"]["status"], "runs-out")
        self.assertLess(report["sides"]["gemini"]["projected_at_reset"], 100)
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertEqual(report["route"]["action"], "wait")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

    def test_s4_both_run_out_picks_lower_weekly_projection(self):
        self.history(later(48), {23.5: 27, 0.1: 75})
        self.saved(gemini=[(23.5, 40, later(48))])
        self.gemini(64, later(48))
        wait_report = self.run_pace(
            claude_usage(75, later(48)), "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(wait_report["route"]["side"], "gemini")
        self.assertEqual(wait_report["route"]["action"], "wait")
        self.assertNotRegex(wait_report["route"]["why"], r"[0-9]")

        handoff_report = self.run_pace(
            claude_usage(75, later(48)), "--eligible", "claude,gemini",
            "--current-side", "claude",
            "--limited", f"claude={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(handoff_report["route"]["side"], "gemini")
        self.assertEqual(handoff_report["route"]["action"], "handoff")
        self.assertNotRegex(handoff_report["route"]["why"], r"[0-9]")

    def test_s4_running_worker_without_opposite_capacity_waits_on_current(self):
        self.gemini(20, later(48))
        report = self.run_pace(
            "", "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(report["route"]["side"], "gemini")
        self.assertEqual(report["route"]["action"], "wait")
        self.assertNotRegex(report["route"]["why"], r"[0-9]")

    def test_s4_current_without_weekly_reading_hands_off_to_runs_out_opposite(self):
        self.history(later(48), {23.5: 27, 0.1: 75})
        report = self.run_pace(
            claude_usage(75, later(48)), "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(2))}",
        )
        self.assertEqual(report["route"]["side"], "claude")
        self.assertEqual(report["route"]["action"], "handoff")

    def test_urgent_override_never_waits_on_gemini(self):
        self.gemini(20, later(48))
        report = self.run_pace(
            claude_usage(80, later(48)), "--eligible", "claude",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.1))}/{iso(later(0.2))}",
        )
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNotIn("action", report["route"])

    def test_weekly_limit_with_current_side_hands_off_immediately(self):
        self.gemini(95, later(48))
        report = self.run_pace(
            claude_usage(40, later(48)), "--eligible", "claude,gemini",
            "--current-side", "gemini",
            "--limited", f"gemini={iso(ago(0.5))}",
        )
        self.assertEqual(report["route"]["side"], "claude")
        self.assertNotIn("action", report["route"])


if __name__ == "__main__":
    unittest.main()
