# OctoPrint-PrusaLevelingGuide

This plugin guides fine bed adjustments on the Prusa MK3, MK3S, MK3S+, MK3.5, and MK3.5S using a bed adjustment modification such as the Nylock mod.

## Setup

In OctoPrint, open **Settings → Plugin Manager → Get More**. Under **From URL**, enter the ZIP URL for this fork and click **Install**.

```text
https://github.com/jeffgregx2/OctoPrint-PrusaLevelingGuide/archive/refs/heads/master.zip
```

The URL installs the version published on the fork’s `master` branch. To install a pre-release build supplied as a ZIP, use **Upload a file** in the same dialog.

After installing, open **Settings → Plugins → Prusa Leveling Guide**. Choose the **Printer family** that matches the printer's current model, including any upgrade, then click **Save**.

| Your printer | Select this preset | Probe and report commands |
| --- | --- | --- |
| MK3, MK3S, or MK3S+ | **MK3 / MK3S / MK3S+** | `G80` probes the bed and `G81` reports the mesh. |
| MK3.5 or MK3.5S, including a printer upgraded from the MK3 family | **MK3.5 / MK3.5S (xBuddy)** | `G29` probes the bed and `G29 T1` reports the mesh. |

![Prusa Leveling Guide settings showing the MK3.5 / MK3.5S preset, its mesh leveling script, and the move-after-leveling field](mk35s-settings.png)

- **Mesh leveling script.** The preset script is a read-only preview. Use it as supplied for a standard setup. If your printer needs a different sequence, select **Custom commands**, enter your homing and probing steps, then choose your printer model under **Mesh report format**. The plugin adds `G81` for **MK3 / MK3S / MK3S+** or `G29 T1` for **MK3.5 / MK3.5S**. If your script already has a matching report command, the plugin uses it where it appears. Existing MK3.5 family scripts can also use `G29 T`.
- **Move after leveling.** Leave the default `G1 Z60 Y210 F6000` if it gives you enough room to reach the screws. You can change this command independently of the preset. Make sure any replacement stays within your printer's travel limits and clears the printhead and bed for adjustments. The move runs after a successful leveling round.

Existing custom scripts and move commands are preserved on upgrade.

## Compatibility

- **OctoPrint 2.0.3**, the latest stable release as of December 26, 2026, was verified with the plugin using synthetic serial tests. [OctoPrint 2.0.3 release notes](https://github.com/OctoPrint/OctoPrint/releases/tag/2.0.3)
- **Prusa MK3.5S with Buddy firmware 8.0.3+17111** completed a full bed calibration on hardware, including homing and screw adjustments. [Prusa Buddy 8.0.3 release notes](https://github.com/prusa3d/Prusa-Firmware-Buddy/releases/tag/v8.0.3)

## Guides

* [Silicone Mod for the MK3](https://www.schweinert.com/silicone-bed-level-mod-prusa-mk3)
* [Silicone Mod for the MINI](https://github.com/bbbenji/PMSBLM)
* [Nylock Mod for the MK3S](https://www.rearvuemirror.com/guides/nylock-mod-for-the-mk3s)
* [Bed Leveling without Wave Springs](https://github.com/PrusaOwners/prusaowners/wiki/Bed_Leveling_without_Wave_Springs)

## Known Issues
* If the tab reports an incomplete mesh, check that the selected printer family and report format match your firmware. Check OctoPrint’s Terminal for the printer response before retrying. The tab retains the prior mesh and its timestamp when a round fails.
* Z Calibration can effect bed leveling. If you re-calibrate your Z-axis after leveling your bed, it might look like the whole left or right side of the bed is suddenly higer/lower than the other side. The reason for this is, that the Z-axis leadscrews might have changed their angular position relative to each other due to soft mechanical upper stops. If this is the case, try to rotate one of the leadscrews by hand by one or two clicks instead of re-adjusting the bed again.

## Preheating profiles

The profiles listed for preheating are the temperature profiles defined in octoprint.  To define more, browse to Settings->Temperatures.  You can also define temperature profiles that just preheat the bed, just the nozzle, or use the default ones that preheat both.

![Temperature Settings](preheat.png)

## Probing density

The MK3 preset uses the printer's probe setting. Legacy firmware 3.14.0 reports a 7×7 grid, including after 3×3 probing. To force 3×3 probing, use the Custom commands option with the legacy report format and `G80 N3`.

The MK3.5 family probes up to 49 points in its full-bed routine. Buddy firmware 8.0.3 reports a 21×21 grid that includes positions between physical samples. Both printer families use the same nine adjustment locations in the tab.

## Adjusting your bed

Once you're ready to adjust using this plugin, pull up the tab in your octoprint instance.  Decide if you want to preheat the bed while making adjustments.  Preheating isn't absolutely necessary for your initial adjustments, but really fine tuning the bed should be done preheated, as the values will change when things are heated.

So select your profile and whether to preheat, then click begin adjusting.  The plugin will:
- Preheat (if enabled)
- Send the mesh level command and retrieve results
- Wait for the command to complete
- Send gcode to move the bed and extruder out of the way
- Update the UI with the values

Once the UI is updated, the status will change to *Results received*.  This is your opportunity to adjust the screws.  The raw value view does not provide the direction to turn the screws.  If it's a negative value, loosen the screw.  If it's positive, tighten the screw.

All of the other views display an arrow next to the value to show which direction to rotate the screw.  Once you've made your adjustments, click continue to start another mesh check and update the UI with the new values.  If you've gotten your bed to a variance you're happy with, click **Finished**.  If the printer was preheated, this will disable the preheating.

If a round fails, use **Retry** to start a fresh round or **Finished** to exit.

*TODO: Allow configuration of a 'target bed variance' and alert whenever the bed is higher than the target variance - will only work if you configure your print start/print finish gcode to include G81*

You have the option of viewing the values in a table view or overlayed on a photo of the heatbed.  You can also customize whether you view raw values, degrees, decimal turns, or factional turns.

**Configuration View**
![Config View](config.png)

**Beta Bed View**
![Beda view](bed.png)

**Bed View**
![Bed view](bed_old.png)

**Table View**
![Table view](table.png)




## Inspirations

- [Bed Leveling without Wave Springs](https://github.com/PrusaOwners/prusaowners/wiki/Bed_Leveling_without_Wave_Springs) obviously I would not have written this plugin without this awesome mod/guide
- [OctoPrint-PrusaMeshMap](https://github.com/PrusaOwners/OctoPrint-PrusaMeshMap) This is the plugin I used previously to adjust my bed.  It works, but I wanted something a little more automated.  Some of the code for detecting g81 response was used from this plugin.
- [g81_level_guide](https://gitlab.com/gnat.org/g81_level_guide) I like the idea of this script because it automates the process, but I didn't like that it clears my preheat when connecting and that it was a pain to get running on a pi.  The idea inspired me to write this plugin.
- [g81_relative](https://github.com/pcboy/g81_relative) This is the site I originally used for converting my g81 values to relative numbers.  This is what inspired me to add all the different calculation types.


## G81 Output Handler

Just like the PrusaMeshMap plugin, this plugin has a handler that is watching output received from the printer **at all times**. This means you can place a G81 in octoprint's or your slicer's start or stop gcode and the plugin will update its values after every print.

## Z Calibration can effect bed leveling

Note from *Spacemarine2018*

If you re-calibrate your Z-axis after leveling your bed, it might look like the whole left or right side of the bed is suddenly higer/lower than the other side. The reason for this is, that the Z-axis leadscrews might have changed their angular position relative to each other due to soft mechanical upper stops. If this is the case, try to rotate one of the leadscrews by hand by one or two clicks instead of re-adjusting the bed again.
