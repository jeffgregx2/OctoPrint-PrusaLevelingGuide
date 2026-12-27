"""Printer-specific command presets and mesh report parsing."""

from dataclasses import dataclass, field
import math
import re


DEFAULT_MESH_GCODE = (
    "G28 W ; home all without mesh bed level\n"
    "M400\n"
    "G80; mesh bed leveling\n"
    "G81 ; check mesh leveling results"
)
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")
LEGACY_HEADER = re.compile(r"Num X,Y:\s*(\d+)\s*,\s*(\d+)")
BUDDY_ROW = re.compile(r"(\d+)\s*\|(.*)")
GCODE = re.compile(r"^G(\d+)(?![\d.])\s*(.*)$", re.IGNORECASE)
PARAMETER = re.compile(r"([A-Z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))?", re.IGNORECASE)


def script_commands(script):
    return [
        command
        for line in script.splitlines()
        if (command := line.split(";", 1)[0].strip())
    ]


class MeshReportError(ValueError):
    pass


@dataclass
class MeshReport:
    format: str
    size: int
    adjustment_indices: tuple
    rows: list = field(default_factory=list)
    started: bool = False

    def read_line(self, line):
        if not self.started:
            if self.format == "legacy":
                header = LEGACY_HEADER.fullmatch(line)
                if not header:
                    return
                if tuple(map(int, header.groups())) != (self.size, self.size):
                    raise MeshReportError("Unexpected G81 mesh dimensions.")
            else:
                header = "Bed Topography Report for CSV:" if self.format == "tab" else "Bed Topography Report:"
                if line != header:
                    return
            self.started = True
            return

        if self.format == "labeled":
            match = BUDDY_ROW.fullmatch(line)
            if not match:
                return
            row_index, row = match.groups()
            if int(row_index) != self.size - len(self.rows) - 1:
                raise MeshReportError("Unexpected row order in the G29 mesh report.")
            tokens = row.replace("[", " ").replace("]", " ").split()
        elif self.format == "tab":
            if "\t" not in line:
                return
            tokens = line.split("\t")
        else:
            tokens = line.split()
            if not tokens or not NUMBER.fullmatch(tokens[0]):
                return

        if len(self.rows) >= self.size or len(tokens) != self.size:
            raise MeshReportError("Unexpected row dimensions in the mesh report.")

        row = []
        for token in tokens:
            if self.format != "legacy" and token.upper() in {".", "NAN"}:
                row.append(None)
            elif NUMBER.fullmatch(token):
                value = float(token)
                if not math.isfinite(value):
                    raise MeshReportError("Invalid height in the mesh report.")
                row.append(value)
            else:
                raise MeshReportError("Invalid height in the mesh report.")
        self.rows.append(row)

    def relative_heights(self):
        if len(self.rows) != self.size:
            raise MeshReportError("The printer returned an incomplete mesh report.")
        heights = [
            self.rows[row][column]
            for row in self.adjustment_indices
            for column in self.adjustment_indices
        ]
        if any(height is None for height in heights):
            raise MeshReportError("The mesh is missing one or more adjustment points.")
        center = heights[4]
        relative = [height - center for height in heights]
        if not all(math.isfinite(height) for height in relative) or not math.isfinite(max(relative) - min(relative)):
            raise MeshReportError("Invalid adjustment heights in the mesh report.")
        return relative


class LegacyProfile:
    key = "mk3"
    label = "MK3 / MK3S / MK3S+"
    script = DEFAULT_MESH_GCODE
    report_command = "G81"

    def report_for(self, command):
        match = GCODE.fullmatch(command)
        if match and match[1] == "81":
            return MeshReport("legacy", 7, (0, 3, 6))
        return None


class BuddyProfile:
    key = "mk35"
    label = "MK3.5 / MK3.5S (xBuddy)"
    script = "G90 ; use absolute positioning\nG28 ; home all axes\nM400\nG29 ; probe the bed\nG29 T1 ; report the mesh"
    report_command = "G29 T1"

    def report_for(self, command):
        match = GCODE.fullmatch(command)
        if not match or match[1] != "29":
            return None
        for parameter, value in PARAMETER.findall(match[2]):
            if parameter.upper() == "T":
                if value == "" or float(value) == 0:
                    return MeshReport("labeled", 21, (1, 10, 19))
                if float(value) == 1:
                    return MeshReport("tab", 21, (1, 10, 19))
                return None
        return None


PROFILES = {profile.key: profile for profile in (LegacyProfile(), BuddyProfile())}


def infer_report_profile(script):
    commands = script_commands(script)
    matches = [
        key for key, profile in PROFILES.items()
        if any(profile.report_for(command) for command in commands)
    ]
    return matches[0] if len(matches) == 1 else ""
