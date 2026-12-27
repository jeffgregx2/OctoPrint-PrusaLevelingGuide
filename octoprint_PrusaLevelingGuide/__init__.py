"""OctoPrint integration for the Prusa Leveling Guide."""

from dataclasses import dataclass
from threading import RLock
import time
from uuid import uuid4

import flask
import octoprint.plugin
from octoprint.access.permissions import Permissions
from octoprint.events import Events

from .profiles import (
    DEFAULT_MESH_GCODE, PROFILES, MeshReport, MeshReportError,
    infer_report_profile, script_commands,
)


@dataclass
class LevelingRun:
    id: str
    profile: object
    move: list
    deadline: float
    status: str = "waiting"
    message: str = ""
    result: dict = None
    move_sent: bool = False

    @property
    def tag(self):
        return f"plugin:PrusaLevelingGuide:{self.id}"


@dataclass
class Capture:
    connection: object
    report: MeshReport
    deadline: float
    run_id: str = None


class PrusaLevelingGuidePlugin(
    octoprint.plugin.SimpleApiPlugin,
    octoprint.plugin.SettingsPlugin,
    octoprint.plugin.AssetPlugin,
    octoprint.plugin.TemplatePlugin,
    octoprint.plugin.EventHandlerPlugin,
):
    RUN_TIMEOUT = 300
    REPORT_TIMEOUT = 45

    def __init__(self):
        self._lock = RLock()
        self._run = None
        self._capture = None
        self._result = dict(bed_variance=None, values=[], last_result=None)

    def get_settings_defaults(self):
        return dict(
            printer_family="mk3",
            report_profile="",
            mesh_gcode=DEFAULT_MESH_GCODE,
            move_gcode="G1 Z60 Y210 F6000",
            enable_preheat=True,
            enable_preheat_nozzle=True,
            enable_preheat_bed=True,
            selected_profile="",
            selected_view="raw",
            view_type="bed",
        )

    def get_settings_version(self):
        return 1

    def on_settings_migrate(self, target, current):
        if current is None or current < 1:
            script = self._settings.get(["mesh_gcode"])
            if script != DEFAULT_MESH_GCODE:
                self._settings.set(["printer_family"], "custom")
                self._settings.set(["report_profile"], infer_report_profile(script))

    def on_settings_load(self):
        settings = super().on_settings_load()
        # Expose presets from the same source the backend uses for dispatch.
        settings["printer_presets"] = [
            dict(key=profile.key, label=profile.label, script=profile.script)
            for profile in PROFILES.values()
        ]
        return settings

    def on_settings_save(self, data):
        data = dict(data)
        data.pop("printer_presets", None)
        super().on_settings_save(data)

    def get_assets(self):
        return dict(
            js=["js/PrusaLevelingGuide.js"],
            css=["css/PrusaLevelingGuide.css"],
            less=["less/PrusaLevelingGuide.less"],
        )

    def is_template_autoescaped(self):
        return True

    def is_api_protected(self):
        return True

    def get_api_commands(self):
        return dict(start=[], move=["run_id"])

    def on_api_get(self, request):
        run_id = request.args.get("run_id")
        with self._lock:
            self._expire()
            if not run_id:
                return flask.jsonify(self._result)
            if not self._run or self._run.id != run_id:
                flask.abort(404, description="This leveling round is no longer available.")
            run = self._run
            return flask.jsonify(
                run_id=run.id, status=run.status, message=run.message,
                **(run.result if run.result is not None else self._result)
            )

    def on_api_command(self, command, data):
        if not Permissions.CONTROL.can():
            return flask.jsonify(message="Printer control permission is required."), 403
        if not self._printer.is_ready():
            return flask.jsonify(message="The printer must be connected and idle."), 409
        if command == "start":
            return self._start_run()
        if command == "move":
            return self._move_for_run(data["run_id"])

    def _start_run(self):
        family = self._settings.get(["printer_family"])
        if family == "custom":
            profile = PROFILES.get(self._settings.get(["report_profile"]))
            script = self._settings.get(["mesh_gcode"])
        else:
            profile = PROFILES.get(family)
            script = profile.script if profile else ""
        commands = script_commands(script)
        if not profile or not commands:
            return flask.jsonify(message="Choose a printer family and provide a mesh leveling script."), 400

        report_profiles = [
            candidate
            for command in commands
            for candidate in PROFILES.values()
            if candidate.report_for(command) is not None
        ]
        if report_profiles and report_profiles != [profile]:
            return flask.jsonify(
                message="Use one mesh report command that matches the selected printer family."
            ), 400
        if not report_profiles:
            commands.append(profile.report_command)

        move = script_commands(self._settings.get(["move_gcode"]))
        run = LevelingRun(uuid4().hex, profile, move, time.monotonic() + self.RUN_TIMEOUT)
        with self._lock:
            self._expire()
            if self._run and self._run.status == "waiting":
                return flask.jsonify(message="A leveling round is already in progress."), 409
            self._capture = None
            self._run = run
        try:
            # OctoPrint calls the serial hooks from its communication threads.
            self._printer.commands(commands, tags={run.tag})
        except Exception:
            self._logger.exception("Could not send leveling commands")
            message = "Could not send the leveling commands."
            with self._lock:
                if self._run is run:
                    self._fail_run(message)
            return flask.jsonify(message=message), 503
        return flask.jsonify(run_id=run.id)

    def _move_for_run(self, run_id):
        with self._lock:
            run = self._run
            if not run or run.id != run_id or run.status != "complete":
                return flask.jsonify(message="The leveling round is no longer ready for a move."), 409
            if run.move_sent:
                return flask.jsonify(run_id=run.id)
            run.move_sent = True
        try:
            if run.move:
                self._printer.commands(run.move)
        except Exception:
            self._logger.exception("Could not send adjustment move")
            message = "Could not move the printhead for adjustment."
            with self._lock:
                if self._run is run:
                    self._fail_run(message)
            return flask.jsonify(message=message), 503
        return flask.jsonify(run_id=run.id)

    def _fail_run(self, message):
        self._run.status = "failed"
        self._run.message = message
        self._capture = None

    def _expire(self):
        now = time.monotonic()
        if self._capture and now >= self._capture.deadline:
            if self._capture.run_id:
                self._fail_run("Timed out waiting for the mesh report.")
            else:
                self._capture = None
        if self._run and self._run.status == "waiting" and now >= self._run.deadline:
            self._fail_run("Timed out waiting for leveling to complete.")

    def on_event(self, event, payload):
        if event not in (Events.DISCONNECTING, Events.DISCONNECTED, Events.PRINT_STARTED):
            return
        with self._lock:
            self._capture = None
            if self._run and self._run.status in ("waiting", "complete"):
                self._fail_run("The printer disconnected or started a print.")

    def check_for_mesh_response(self, comm, phase, cmd, cmd_type, gcode, subcode=None, tags=None, **kwargs):
        if gcode not in ("G81", "G29"):
            return
        with self._lock:
            self._expire()
            run = self._run
            if run and run.status == "waiting":
                if run.tag not in (tags or ()):
                    return
                profile, run_id = run.profile, run.id
            else:
                if any(tag.startswith("plugin:PrusaLevelingGuide:") for tag in (tags or ())):
                    return
                # Legacy Terminal and print-script reports still refresh the last mesh.
                profile, run_id = PROFILES["mk3"], None
            report = profile.report_for(cmd)
            if report:
                deadline = time.monotonic() + self.REPORT_TIMEOUT
                self._capture = Capture(comm, report, deadline, run_id)

    def mesh_level_check(self, comm, line, *args, **kwargs):
        message = line.strip()
        with self._lock:
            self._expire()
            capture = self._capture
            if not capture or capture.connection is not comm:
                return line
            try:
                if message == "ok" or message.startswith("ok "):
                    values = capture.report.relative_heights()
                    self._result = dict(
                        bed_variance=round(max(values) - min(values), 3),
                        values=values, last_result=time.time(),
                    )
                    self._capture = None
                    if capture.run_id:
                        self._run.result = self._result
                        self._run.status = "complete"
                elif message.startswith(("Error:", "!!", "?")) or (
                    message == "Mesh bed leveling not active."
                ):
                    raise MeshReportError("The firmware could not report the mesh.")
                else:
                    capture.report.read_line(message)
            except MeshReportError as error:
                self._capture = None
                if capture.run_id:
                    self._fail_run(str(error))
        return line

    def on_serial_error(self, comm, error_message, *args, **kwargs):
        with self._lock:
            if self._run and self._run.status == "waiting":
                self._fail_run("The printer reported an error during leveling.")
        return False

    def get_update_information(self):
        return {
            "PrusaLevelingGuide": dict(
                displayName="Prusa Leveling Guide Plugin",
                displayVersion=self._plugin_version,
                type="github_release",
                user="jeffgregx2",
                repo="OctoPrint-PrusaLevelingGuide",
                current=self._plugin_version,
                pip="https://github.com/jeffgregx2/OctoPrint-PrusaLevelingGuide/archive/{target_version}.zip",
            )
        }


__plugin_name__ = "Prusa Leveling Guide"
__plugin_pythoncompat__ = ">=3.9,<4"


def __plugin_load__():
    global __plugin_implementation__, __plugin_hooks__
    plugin = __plugin_implementation__ = PrusaLevelingGuidePlugin()
    __plugin_hooks__ = {
        "octoprint.plugin.softwareupdate.check_config": plugin.get_update_information,
        "octoprint.comm.protocol.gcode.received": plugin.mesh_level_check,
        "octoprint.comm.protocol.gcode.sending": plugin.check_for_mesh_response,
        "octoprint.comm.protocol.gcode.error": plugin.on_serial_error,
    }
