"""Synthetic report replay and OctoPrint hook tests."""

import unittest
from unittest.mock import Mock, patch

import flask

from octoprint_PrusaLevelingGuide import PrusaLevelingGuidePlugin
from octoprint_PrusaLevelingGuide.profiles import PROFILES, infer_report_profile


def legacy_lines():
    return ["Num X,Y: 7,7", "Z search height: 5", "Measured points:"] + [
        "".join(f"  {(10 * y + x) / 100:.5f}" for x in range(7))
        for y in range(6, -1, -1)
    ]


def buddy_lines(labeled=False, omit_adjustment=False):
    rows = []
    for y in range(20, -1, -1):
        cells = []
        for x in range(21):
            missing = x in (0, 20) or (omit_adjustment and x == 10 and y == 10)
            if missing:
                cells.append("." if labeled else "NAN")
            else:
                height = (2 * y + x - 30) / 100
                cells.append(f"[{height:+.3f}]" if labeled and x == 2 and y == 17 else f"{height:+.3f}")
        if labeled:
            rows.extend([f"{y:2d} | " + " ".join(cells), "   |"])
        else:
            rows.append("\t".join(cells))
    header = "Bed Topography Report:" if labeled else "Bed Topography Report for CSV:"
    return [header, "", *rows]


class LevelingTest(unittest.TestCase):
    def setUp(self):
        self.app = flask.Flask(__name__)
        self.plugin = PrusaLevelingGuidePlugin()
        self.plugin._logger = Mock()
        self.plugin._printer = Mock()
        self.plugin._printer.is_ready.return_value = True
        self.settings = self.plugin.get_settings_defaults()
        self.plugin._settings = Mock()
        self.plugin._settings.get.side_effect = lambda key: self.settings[key[0]]
        self.comm = object()

    def command(self, action, **data):
        with self.app.test_request_context(), patch(
            "octoprint_PrusaLevelingGuide.Permissions.CONTROL.can", return_value=True
        ):
            return self.app.make_response(self.plugin.on_api_command(action, data))

    def start(self, family):
        self.settings["printer_family"] = family
        response = self.command("start")
        self.assertEqual(response.status_code, 200)
        return response.json["run_id"]

    def outgoing(self, command, active=True):
        tags = {self.plugin._run.tag} if active else set()
        self.assertIsNone(self.plugin.check_for_mesh_response(
            self.comm, "sending", command, None, command.split()[0], tags=tags
        ))

    def receive(self, lines):
        for line in lines:
            self.assertEqual(self.plugin.mesh_level_check(self.comm, line), line)

    def result(self, run_id=None):
        with self.app.test_request_context(query_string={"run_id": run_id} if run_id else {}):
            return self.plugin.on_api_get(flask.request).json

    def assert_heights(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for observed, target in zip(actual, expected):
            self.assertAlmostEqual(observed, target)

    def test_legacy_passive_report(self):
        self.outgoing("G81", active=False)
        self.receive([*legacy_lines(), "ok"])
        result = self.result()
        self.assert_heights(result["values"], [.27, .30, .33, -.03, 0, .03, -.33, -.30, -.27])
        self.assertEqual(result["bed_variance"], .66)

    def test_buddy_ignores_probe_and_unrelated_report(self):
        run_id = self.start("mk35")
        self.outgoing("G29")
        self.receive(["ok"])
        self.outgoing("G81", active=False)
        self.receive([*legacy_lines(), "ok"])
        self.assertEqual(self.result(run_id)["status"], "waiting")
        self.outgoing("G29 T1")
        report = buddy_lines()
        self.receive([*report[:6], "echo:busy: processing", *report[6:]])
        self.assertEqual(self.result(run_id)["status"], "waiting")
        self.receive(["ok"])
        result = self.result(run_id)
        self.assert_heights(result["values"], [.09, .18, .27, -.09, 0, .09, -.27, -.18, -.09])
        self.assertEqual(result["bed_variance"], .54)

    def test_buddy_labeled_report_and_missing_adjustment_point(self):
        for omit_adjustment in (False, True):
            with self.subTest(missing=omit_adjustment):
                self.settings.update(
                    printer_family="custom", report_profile="mk35", mesh_gcode="G28\nG29\nG29 T",
                )
                run_id = self.start("custom")
                self.outgoing("G29 T")
                self.receive([*buddy_lines(labeled=True, omit_adjustment=omit_adjustment), "ok"])
                result = self.result(run_id)
                if omit_adjustment:
                    self.assertEqual(result["status"], "failed")
                    self.assertIn("missing", result["message"])
                    self.assertEqual(result["bed_variance"], .54)
                else:
                    self.assertEqual(result["status"], "complete")

    def test_partial_report_then_retry(self):
        run_id = self.start("mk35")
        self.outgoing("G29 T1")
        self.receive([*buddy_lines()[:8], "ok"])
        self.assertEqual(self.result(run_id)["status"], "failed")
        self.assertEqual(self.command("move", run_id=run_id).status_code, 409)
        run_id = self.start("mk35")
        self.outgoing("G29 T1")
        self.receive([*buddy_lines(), "ok"])
        self.assertEqual(self.result(run_id)["status"], "complete")
        self.assertEqual(self.command("move", run_id=run_id).status_code, 200)
        self.assertEqual(self.command("move", run_id=run_id).status_code, 200)
        self.assertEqual(self.plugin._printer.commands.call_count, 3)

    def test_timeout_error_and_disconnect(self):
        run_id = self.start("mk35")
        self.outgoing("G29 T1")
        self.plugin._capture.deadline = 0
        self.assertIn("Timed out", self.result(run_id)["message"])

        run_id = self.start("mk35")
        self.assertFalse(self.plugin.on_serial_error(self.comm, "SYNTHETIC"))
        self.assertEqual(self.result(run_id)["status"], "failed")

        run_id = self.start("mk35")
        self.plugin.on_event("Disconnected", {})
        self.assertIn("disconnected", self.result(run_id)["message"])

    def test_permission_idle_and_second_start(self):
        with self.app.test_request_context(), patch(
            "octoprint_PrusaLevelingGuide.Permissions.CONTROL.can", return_value=False
        ):
            self.assertEqual(self.plugin.on_api_command("start", {})[1], 403)
        self.plugin._printer.is_ready.return_value = False
        self.assertEqual(self.command("start").status_code, 409)
        self.plugin._printer.is_ready.return_value = True
        self.start("mk3")
        self.assertEqual(self.command("start").status_code, 409)
        self.assertEqual(self.plugin._printer.commands.call_count, 1)

    def test_migration_retains_command_text(self):
        self.settings["mesh_gcode"] = "G90\nG28\nG29\nG29T1 ; customized"
        self.plugin.on_settings_migrate(1, None)
        self.plugin._settings.set.assert_any_call(["printer_family"], "custom")
        self.plugin._settings.set.assert_any_call(["report_profile"], "mk35")
        self.assertEqual(self.plugin._settings.set.call_count, 2)
        self.assertEqual(infer_report_profile("G81\nG29 T"), "")
        self.assertIsNone(PROFILES["mk35"].report_for("G29 T2"))

    def test_custom_script_adds_report_for_selected_family(self):
        for family, probe, report in (("mk3", "G80", "G81"), ("mk35", "G29", "G29 T1")):
            with self.subTest(family=family):
                self.settings.update(report_profile=family, mesh_gcode=f"G28\n{probe}")
                self.start("custom")
                self.assertEqual(self.plugin._printer.commands.call_args.args, (["G28", probe, report],))
                self.plugin.on_event("Disconnected", {})

    def test_custom_script_keeps_existing_report_in_place(self):
        self.settings.update(report_profile="mk35", mesh_gcode="G28\nG29\nG29 T\nM400")
        self.start("custom")
        self.assertEqual(self.plugin._printer.commands.call_args.args, (["G28", "G29", "G29 T", "M400"],))

    def test_custom_script_rejects_duplicate_or_mismatched_reports(self):
        self.settings.update(printer_family="custom", report_profile="mk35")
        for script in ("G28\nG29\nG81", "G28\nG29\nG29 T\nG29 T1"):
            with self.subTest(script=script):
                self.settings["mesh_gcode"] = script
                self.assertEqual(self.command("start").status_code, 400)
        self.plugin._printer.commands.assert_not_called()


if __name__ == "__main__":
    unittest.main()
