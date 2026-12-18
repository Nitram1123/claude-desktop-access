"""Import the complete plug-in in a simulated NVDA host."""
import importlib.util
import sys
from unittest.mock import Mock, patch

from test_claude import PLUGIN


def loadPlugin():
	"""Import the complete plug-in, replacing host APIs, never executing real UI."""
	mods = {name: Mock() for name in (
		"addonHandler", "api", "braille", "config", "globalPluginHandler", "gui", "inputCore",
		"keyboardHandler", "queueHandler", "speech", "textInfos", "ui", "versionInfo", "winUser", "wx",
		"controlTypes", "gui.settingsDialogs", "logHandler", "speech.extensions", "nvwave", "tones",
	)}
	mods["wx"].Dialog = object
	mods["globalPluginHandler"].GlobalPlugin = object
	mods["gui.settingsDialogs"].SettingsPanel = object
	mods["gui.settingsDialogs"].NVDASettingsDialog.categoryClasses = []
	mods["config"].conf.spec = {}
	spec = importlib.util.spec_from_file_location("_activity_host", PLUGIN / "__init__.py")
	module = importlib.util.module_from_spec(spec)
	mods[spec.name] = module
	with patch.dict(sys.modules, mods), patch("builtins._", lambda text: text, create=True):
		spec.loader.exec_module(module)
	module._ = lambda text: text
	return module


host = loadPlugin()
activityFields = host.activityFields
