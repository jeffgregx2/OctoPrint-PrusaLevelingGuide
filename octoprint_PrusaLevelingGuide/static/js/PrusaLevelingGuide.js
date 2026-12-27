/*
 * View model for OctoPrint-Levelingguide
 *
 * Author: Scott Rini
 * License: AGPLv3
 */


const ICONS = {
	center: "\uf140",
	tighten: "\uf01e",
	loosen: "\uf0e2"
};

const dimensions = {
	x: 590,
	y: 455
};

const canvasLocations = [
	// upper left
	{
		x: 70,
		y: 65
	},
	// upper center
	{
		x: 250,
		y: 65
	},
	// upper right
	{
		x: 440,
		y: 65
	},
	// middle left
	{
		x: 65,
		y: 230
	},
	// center
	{
		x: 250,
		y: 230
	},
	// middle right
	{
		x: 440,
		y: 230
	},
	// bottom left
	{
		x: 50,
		y: 400
	},
	// bottom center
	{
		x: 250,
		y: 400
	},
	// bottom right
	{
		x: 440,
		y: 400
	}
];
function gcd(a, b) {
	return (b) ? gcd(b, a % b) : a;
}
var decimalToFraction = function (_decimal) {
	_decimal = _decimal.toFixed(2);
	if (_decimal == parseInt(_decimal)) {
		return {
			top: parseInt(_decimal),
			bottom: 1,
			display: parseInt(_decimal) + '/' + 1
		};
	}
	else {
		var top = _decimal.toString().includes(".") ? _decimal.toString().replace(/\d+[.]/, '') : 0;
		var bottom = Math.pow(10, top.toString().replace('-','').length);
		if (_decimal >= 1) {
			top = +top + (Math.floor(_decimal) * bottom);
		}
		else if (_decimal <= -1) {
			top = +top + (Math.ceil(_decimal) * bottom);
		}

		var x = Math.abs(gcd(top, bottom));
		return {
			top: (top / x),
			bottom: (bottom / x),
			display: (top / x) + '/' + (bottom / x)
		};
	}
};

function perc2color(perc,min,max) {
	var base = (max - min);

	if (base == 0) { perc = 100; }
	else {
		perc = (perc - min) / base * 100; 
	}
	var r, g, b = 0;
	if (perc < 50) {
		r = 255;
		g = Math.round(5.1 * perc);
	}
	else {
		g = 255;
		r = Math.round(510 - 5.10 * perc);
	}
	var h = r * 0x10000 + g * 0x100 + b * 0x1;
	return '#' + ('000000' + h.toString(16)).slice(-6);
}

$(function() {
	function PrusaLevelingGuideViewModel(parameters) {
		var self = this;

		self.loginStateViewModel = parameters[0];
		self.settingsViewModel = parameters[1];
		self.controlViewModel = parameters[2];
		self.accessViewModel = parameters[3];
		self.temperatureViewModel = parameters[4];
		

		// state variables
		self.isRunning = ko.observable(false);
		self.isPaused = ko.observable(false);
		
		// settings and DOM data
		self.enablePreheat = ko.observable(true);
		self.enablePreheatNozzle = ko.observable(true);
		self.enablePreheatBed = ko.observable(true);
		self.selectedProfile = ko.observable();
		self.availableProfiles = ko.observableArray([]);
		self.currentStatus = ko.observable('Idle');
		self.viewType = ko.observable('table');
		self.selectedView = ko.observable();
		self.bedTemperature = ko.observable('');
		self.nozzleTemperature = ko.observable('');
		
		
		// Data from MT
		self.routeData = ko.observable({values: []});
		self.bedVariance = ko.observable();
		self.lastUpdated = ko.observable();
		self.maxValue = null;
		self.bedValues = ko.observableArray([]);
		
		// JS helpers
		self.waitTimer = null;
		self.failed = ko.observable(false);
		self.canControl = ko.pureComputed(function () {
			return self.loginStateViewModel.hasPermissionKo(self.accessViewModel.permissions.CONTROL) &&
				self.controlViewModel.isReady();
		});

		self.printerFamilies = ko.pureComputed(function () {
			var settings = self.settingsViewModel.settings.plugins.PrusaLevelingGuide;
			return ko.toJS(settings.printer_presets) || [];
		});
		self.printerFamilyOptions = ko.pureComputed(function () {
			return self.printerFamilies().concat({key: "custom", label: "Custom commands"});
		});
		self.presetPreview = ko.pureComputed(function () {
			var family = self.settingsViewModel.settings.plugins.PrusaLevelingGuide.printer_family();
			var preset = self.printerFamilies().find(function (item) { return item.key === family; });
			return preset ? preset.script : "";
		});

		const pluginId = "PrusaLevelingGuide";
		const requestTimeout = 8000;
		const preheatTimeout = 15 * 60 * 1000;
		const roundTimeout = 330 * 1000;
		var heaters = [];
		
		self.switchToTable = function () {
			self.viewType("table");
		}
		
		self.switchToBed = function () {
			self.viewType("bed");
		}
		// initialization
		self.onStartupComplete = function () {

			self.canvas = document.getElementById("PrusaLevelingGuide-bedLayout");
			self.ctx = self.canvas.getContext("2d");
			self.ctx.font = '900 18px "Font Awesome 5 Free"';
			self.heatbedImage = new Image();
			self.heatbedImage.onload = function () {
				if (self.routeData().values.length) {
					self.updateBedValues();
				} else {
					self.drawBed();
				}
			};
			self.heatbedImage.src = OctoPrint.getBlueprintUrl(pluginId) + 'static/img/photo_heatbed.png';
			self.routeData.subscribe(self.updateBedValues);

			// populate available profiles in dropdown
			self.availableProfiles(self.settingsViewModel.temperature_profiles());

			// sort by extruder temperature
			self.availableProfiles(self.availableProfiles().sort(function (a, b) { return (a.extruder > b.extruder) ? 1 : -1}));
			
			self.currentSettings = self.settingsViewModel.settings.plugins.PrusaLevelingGuide;
			// if we have stored preheat settings or selected profile, select them in the DOM
			if (self.currentSettings.enable_preheat) {
				self.enablePreheat(self.currentSettings.enable_preheat());
			}
			if (self.currentSettings.enable_preheat_bed) {
				self.enablePreheatBed(self.currentSettings.enable_preheat_bed());
			}
			if (self.currentSettings.enable_preheat_nozzle) {
				self.enablePreheatNozzle(self.currentSettings.enable_preheat_nozzle());
			}
			if (self.currentSettings.selected_view) {
				self.selectedView(self.currentSettings.selected_view());
			}
			if (self.currentSettings.view_type) {
				self.viewType(self.currentSettings.view_type());
			}
			
			
			// subscribe to observables to save the new values
			self.enablePreheat.subscribe(function (newValue) {
				self.currentSettings.enable_preheat(self.enablePreheat());
			});

			self.enablePreheatNozzle.subscribe(function (newValue) {
				self.currentSettings.enable_preheat_nozzle(self.enablePreheatNozzle());
			});

			self.enablePreheatBed.subscribe(function (newValue) {
				self.currentSettings.enable_preheat_bed(self.enablePreheatBed());
			});
			
			self.selectedProfile.subscribe(function (newValue) {
				
				var profile = self.availableProfiles().filter(function (obj) {
					return obj.name == self.selectedProfile()
				});

				if (profile.length) {
					profile = profile[0];
					self.bedTemperature(profile.bed);
					self.nozzleTemperature(profile.extruder);
				}

				self.currentSettings.selected_profile(newValue);
			});
			if (self.currentSettings.selected_profile) {
				self.selectedProfile("");
				self.selectedProfile(self.currentSettings.selected_profile());
			}
			else if (self.availableProfiles().length) {
				self.selectedProfile("");
				self.selectedProfile(self.availableProfiles()[0].name);
			}
			
			self.selectedView.subscribe(function (newValue) {
				self.currentSettings.selected_view(newValue);
			});
			
			self.viewType.subscribe(function (newValue) {
				self.currentSettings.view_type(newValue);
			});
			
			
			
			self.selectedView.subscribe(function (newValue) {
				self.updateBedValues();
			})
			
			self.refreshFromAPI();
		}
 
 		self.convertToDecimalTurns = function (value) {
 			var turns = (value / 0.5);
 			return  turns;
 		}
 		
		self.convertToDegrees = function (value) {
			var degrees = ((value / 0.5) * 360);
			return degrees;
		}
		
		self.updateBedValueDirection = function (point, value) {
			if (value == 0) {
				$('.bedvalue-' + point + '-direction').addClass('fa-bullseye');
			}
			else {
				$('.bedvalue-' + point + '-direction').addClass((value < 0) ? 'fa-undo' : 'fa-repeat');
			}
		}

		self.drawBed = function () {
			self.ctx.clearRect(0, 0, dimensions.x, dimensions.y);
			if (self.heatbedImage.complete && self.heatbedImage.naturalWidth) {
				self.ctx.drawImage(self.heatbedImage, 50, 0);
			}
		};

		// Update the DOM with bed values from the API
		self.updateBedValues = function () {
			var data = self.routeData();


			if (!data.values.length) {
				return;
			}
			
			self.bedVariance(data.bed_variance);
			$('.variance strong').css('border-color', perc2color(1 - data.bed_variance, 0, 1.5));

			
			let maxValue = 0;
			for (let i = 0; i < data.values.length; i++) {
				if (Math.abs(data.values[i]) > maxValue) {
					maxValue = Math.abs(data.values[i]);
				}
			}
			
			var newBedValues = [];
			for (let i = 0; i < data.values.length; i++) {
				let valueColor = perc2color(Math.abs(data.values[i]), maxValue, 0);
				$('.bedvalue-' + i).css('border', '1px solid ' + valueColor);
				
				// center point, so just use 0
				if (i == 4) {
					newBedValues.push(0);
					continue;
				}
				// remove the icons at first
				$('.bedvalue-' + i + '-direction').removeClass('fa-repeat fa-undo fa-bullseye');
				
				// determine which view we are using, calculate our value
				// set our appropriate icon, then add it to the array to update the DOM
				if (self.selectedView() == "degrees") {
					var value = self.convertToDegrees(data.values[i]);
					newBedValues.push(Math.abs(value).toFixed(1)  + '°');
				}
				else if (self.selectedView() == "decimal") {
					var value = self.convertToDecimalTurns(data.values[i]);
					newBedValues.push(Math.abs(value).toFixed(3));
				}
				else if (self.selectedView() == "fraction") {
					var value = self.convertToDecimalTurns(data.values[i]);
					var fraction = decimalToFraction(value);
					if (fraction.top == 0) {
						newBedValues.push(0);
					}
					else {
						newBedValues.push(Math.abs(fraction.top) + '/' + fraction.bottom);
					}
				}
				else {
					newBedValues.push(data.values[i].toFixed(5));
				}

				self.updateBedValueDirection(i, data.values[i]);
				
				
			}

			self.drawBed();
			canvasLocations.forEach((location, i) => {
				let valueColor = perc2color(Math.abs(data.values[i]), maxValue, 0);
				self.ctx.beginPath();
				self.ctx.fillStyle = "black";
				// rectangle background

				self.ctx.strokeStyle = "white";
				self.ctx.fillRect(location.x - 5, location.y - 20, 100, 25);
				// rectangle border
				self.ctx.rect(location.x - 5, location.y - 20, 100, 25);
				self.ctx.stroke();
			
				self.ctx.fillStyle = "white";
				self.ctx.strokeStyle = "grey";
				self.ctx.strokeText(newBedValues[i], location.x, location.y);
				self.ctx.fillText(newBedValues[i], location.x, location.y);

				let text = "";

				if (data.values[i] == 0) {
					text = ICONS.center;
				}
				else {
					text = (data.values[i] < 0) ? ICONS.loosen : ICONS.tighten;
				}
				self.ctx.fillText(text, location.x + 75, location.y);
				self.ctx.strokeStyle = valueColor;
				self.ctx.stroke();
			});
			
			self.bedValues(newBedValues);
			var d = new Date(data.last_result * 1000);
			
			self.lastUpdated(d.toLocaleString());

		}
		
		function requestError(error, fallback) {
			return (error.responseJSON && error.responseJSON.message) || error.message || fallback;
		}

		self.refreshFromAPI = function () {
			$('#refreshBtn i').addClass('fa-spin');
			return OctoPrint.simpleApiGet(pluginId, {timeout: requestTimeout})
				.done(function (response) {
					if (!self.isRunning()) self.routeData(response);
				})
				.fail(function (error) {
					if (!self.isRunning()) {
						self.currentStatus(requestError(error, 'Could not load the last mesh.'));
					}
				})
				.always(function () { $('#refreshBtn i').removeClass('fa-spin'); });
		};

		function setHeaterTarget(heater, target) {
			const key = heater.key();
			if (key === "bed") {
				return OctoPrint.printer.setBedTargetTemperature(target, {timeout: requestTimeout});
			}
			return OctoPrint.printer.setToolTargetTemperatures({[key]: target}, {timeout: requestTimeout});
		}

		async function clearPreheat() {
			const results = await Promise.allSettled(heaters.map(function (heater) {
				return setHeaterTarget(heater, 0);
			}));
			heaters = heaters.filter(function (_, index) {
				return results[index].status === "rejected";
			});
			return heaters.length === 0;
		}

		async function recover(error) {
			self.failed(true);
			const message = requestError(error, 'The leveling request failed.');
			self.currentStatus(message);
			const cooled = await clearPreheat();
			if (!cooled) {
				self.currentStatus(message + ' Could not turn off preheat. Check the heater targets.');
			}
			self.isPaused(true);
		}

		function pollRun(runId, deadline) {
			OctoPrint.simpleApiGet(pluginId, {timeout: requestTimeout, data: {run_id: runId}})
				.done(function (response) {
					if (response.status === "failed") {
						recover(new Error(response.message));
					} else if (response.status === "complete") {
						self.routeData(response);
						OctoPrint.simpleApiCommand(pluginId, "move", {run_id: runId}, {timeout: requestTimeout})
							.done(function () {
								self.currentStatus('Results received. Make adjustments, then click Continue.');
								self.isPaused(true);
							})
							.fail(recover);
					} else if (Date.now() >= deadline) {
						recover(new Error('Timed out waiting for leveling results.'));
					} else {
						self.waitTimer = setTimeout(function () { pollRun(runId, deadline); }, 2000);
					}
				})
				.fail(recover);
		}

		function sendLevelCommand() {
			self.currentStatus('Sending mesh level G-code');
			OctoPrint.simpleApiCommand(pluginId, "start", {}, {timeout: requestTimeout})
				.done(function (response) {
					self.currentStatus('Waiting for mesh level to complete');
					pollRun(response.run_id, Date.now() + roundTimeout);
				})
				.fail(recover);
		}

		self.continueAdjustment = function () {
			if (!self.isPaused() || !self.canControl()) return;
			if (self.failed()) {
				self.beginAdjustment();
			} else {
				self.isPaused(false);
				sendLevelCommand();
			}
		};

		self.finishedLeveling = async function () {
			if (!self.isPaused()) return;
			self.isPaused(false);
			clearTimeout(self.waitTimer);
			if (!await clearPreheat()) {
				self.failed(true);
				self.currentStatus('Could not turn off preheat. Check the heater targets, then click Finished to retry.');
				self.isPaused(true);
				return;
			}
			self.currentStatus('Idle');
			self.failed(false);
			self.isRunning(false);
		};

		self.beginAdjustment = async function () {
			if (!self.canControl() || (self.isRunning() && !self.isPaused())) return;
			self.isRunning(true);
			self.isPaused(false);
			self.failed(false);

			const access = self.accessViewModel.permissions;
			if (self.loginStateViewModel.hasPermission(access.SETTINGS)) {
				const settings = self.currentSettings;
				self.settingsViewModel.saveData({plugins: {PrusaLevelingGuide: {
					enable_preheat: settings.enable_preheat(),
					enable_preheat_nozzle: settings.enable_preheat_nozzle(),
					enable_preheat_bed: settings.enable_preheat_bed(),
					selected_profile: settings.selected_profile(),
					selected_view: settings.selected_view(),
					view_type: settings.view_type()
				}}});
			}

			try {
				if (heaters.length && !await clearPreheat()) {
					throw new Error('Could not reset the previous preheat targets.');
				}
				if (!self.enablePreheat()) {
					sendLevelCommand();
					return;
				}

				const profile = self.availableProfiles().find(function (item) {
					return item.name === self.selectedProfile();
				});
				if (!profile) throw new Error('Select a preheat profile.');
				const targets = [];
				if (self.enablePreheatNozzle()) {
					targets.push({heater: self.temperatureViewModel.tools()[0], target: profile.extruder});
				}
				if (self.enablePreheatBed()) {
					targets.push({heater: self.temperatureViewModel.bedTemp, target: profile.bed});
				}
				if (!targets.length || targets.some(function (item) {
					return !item.heater || !Number.isFinite(item.target) || item.target < 0;
				})) {
					throw new Error('Select an available heater for preheat.');
				}

				self.currentStatus('Preheating');
				// Even an HTTP failure can follow a successfully dispatched heater command.
				heaters = targets.map(function (item) { return item.heater; });
				const results = await Promise.allSettled(targets.map(function (item) {
					return setHeaterTarget(item.heater, item.target);
				}));
				if (results.some(function (result) { return result.status === "rejected"; })) {
					throw new Error('Could not set the preheat targets.');
				}

				const deadline = Date.now() + preheatTimeout;
				function checkPreheat() {
					if (!self.canControl()) {
						recover(new Error('The printer became unavailable during preheat.'));
					} else if (targets.every(function (item) { return item.heater.actual() >= item.target; })) {
						sendLevelCommand();
					} else if (Date.now() >= deadline) {
						recover(new Error('Timed out waiting for preheat.'));
					} else {
						self.waitTimer = setTimeout(checkPreheat, 3000);
					}
				}
				checkPreheat();
			} catch (error) {
				recover(error);
			}
		};

	}

	/* view model class, parameters for constructor, container to bind to
	 * Please see http://docs.octoprint.org/en/master/plugins/viewmodels.html#registering-custom-viewmodels for more details
	 * and a full list of the available options.
	 */
	OCTOPRINT_VIEWMODELS.push({
		construct: PrusaLevelingGuideViewModel,
		// ViewModels your plugin depends on, e.g. loginStateViewModel, settingsViewModel, ...
		dependencies: [ "loginStateViewModel", "settingsViewModel", "controlViewModel", "accessViewModel", "temperatureViewModel"],
		// Elements to bind to, e.g. #settings_plugin_levelingguide, #tab_plugin_levelingguide, ...
		elements: [ "#settings_plugin_PrusaLevelingGuide", "#tab_plugin_PrusaLevelingGuide" ]
	});
});
