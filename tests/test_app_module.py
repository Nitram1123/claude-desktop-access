"""Exercise application-only commands in a simulated NVDA host."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "appModules/claude.py"
PLUGIN = ROOT / "globalPlugins/claudeDesktopAccess/__init__.py"


def load(name, path):
	spec = importlib.util.spec_from_file_location(name, path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


adapter = load("claudeAdapter", PLUGIN.parent / "claudeAdapter.py")
browserAccess = load("browserAccess", PLUGIN.parent / "browserAccess.py")
windowContext = load("windowContext", PLUGIN.parent / "windowContext.py")


def normalized(identifier):
	"""Match inputCore's case- and modifier-order-independent gesture keys."""
	source, keys = identifier.lower().split(":", 1)
	return source + ":" + "+".join(sorted(keys.split("+")))


def keyboard(keys, layout="desktop"):
	"""NVDA supplies a layout-specific identifier and a generic one."""
	identifiers = (f"kb({layout}):{keys}", f"kb:{keys}")
	return SimpleNamespace(
		identifiers=identifiers, normalizedIdentifiers=tuple(map(normalized, identifiers)),
	)


class HostAppModule:
	"""Model the binding table used by NVDA's ScriptableObject.getScript."""
	def __init__(self):
		self.bindings = {}
		for identifier, name in self._AppModule__gestures.items():
			self.bindGesture(identifier, name)
		for attribute in dir(type(self)):
			if attribute.startswith("script_"):
				options = getattr(self, attribute).options
				for key in ([options["gesture"]] if "gesture" in options else options.get("gestures", ())):
					self.bindGesture(key, attribute.removeprefix("script_"))

	def bindGesture(self, identifier, name):
		self.bindings[normalized(identifier)] = getattr(type(self), "script_" + name)

	def getScript(self, gesture):
		for identifier in gesture.normalizedIdentifiers:
			if identifier in self.bindings:
				return self.bindings[identifier].__get__(self)
		return None


class GestureProfile:
	"""Keep NVDA's class-specific personal mappings separate from built-in bindings."""
	APP = "appModules.claude.AppModule"
	OLD = "globalPlugins.claudeDesktopAccess.GlobalPlugin"

	def __init__(self):
		self.entries = {}

	def assign(self, keys, name, owner=APP):
		self.entries[owner, normalized("kb:" + keys)] = name

	def resolve(self, focus, gesture):
		# A personal mapping may bypass AppModule.getScript. Its action must
		# still revalidate foreground focus just before making any change.
		app = getattr(focus, "appModule", None)
		if not isinstance(app, HostAppModule):
			return None
		for identifier in gesture.normalizedIdentifiers:
			key = self.APP, identifier
			if key in self.entries:
				name = self.entries[key]
				if name is None:
					return None
				handler = getattr(app, "script_" + name, None)
				if handler is not None:
					return handler
		return app.getScript(gesture)


class AppModuleTests(unittest.TestCase):
	def host(self):
		def script(**options):
			def decorate(method):
				method.options = options
				return method
			return decorate
		viewer = Mock()
		win = SimpleNamespace(
			GA_ROOT=2, GA_ROOTOWNER=3,
			getAncestor=lambda hwnd, kind: hwnd,
			getForegroundWindow=Mock(return_value=4),
			isWindowVisible=Mock(return_value=True), getWindowStyle=Mock(return_value=0),
		)
		api = Mock()
		modules = {
			"addonHandler": SimpleNamespace(initTranslation=lambda: None),
			"appModuleHandler": SimpleNamespace(AppModule=HostAppModule),
			"ui": viewer, "api": api, "textInfos": Mock(), "winUser": win,
			"globalPlugins.claudeDesktopAccess.windowContext": windowContext,
			"globalPlugins.claudeDesktopAccess.claudeAdapter": adapter,
			"globalPlugins.claudeDesktopAccess.browserAccess": browserAccess,
			"editableText": SimpleNamespace(EditableText=object),
			"logHandler": SimpleNamespace(log=Mock()),
			"scriptHandler": SimpleNamespace(script=script, isScriptWaiting=Mock(), willSayAllResume=Mock()),
		}
		modulePatch = patch.dict(sys.modules, modules)
		modulePatch.start()
		self.addCleanup(modulePatch.stop)
		with patch("builtins._", lambda text: text, create=True):
			module = load("claude", APP)
		app = module.AppModule()
		self.plugin = Mock()
		module._activeToolkitPlugin = lambda: self.plugin
		self.win = win
		self.focus = SimpleNamespace(appModule=app, windowHandle=4, role="button", states=set())
		self.doc = SimpleNamespace(windowHandle=4, role="document", value="https://claude.ai/epitaxy/local_one")
		self.api = api
		api.getFocusObject.return_value = self.focus
		api.getFocusAncestors.return_value = [self.doc]
		return app, viewer

	def bindings(self, app):
		bindings = dict(app._AppModule__gestures)
		for name in dir(app):
			if not name.startswith("script_"):
				continue
			method = getattr(app, name)
			key = method.options.get("gesture")
			if key:
				self.assertNotIn(key, bindings)
				bindings[key] = name.removeprefix("script_")
		return bindings

	def optionalCommands(self, app):
		bound = set(self.bindings(app).values())
		return sorted(name[7:] for name in dir(app) if name.startswith("script_") and name[7:] not in bound)

	def assignEveryCommand(self, app):
		result = {key.removeprefix("kb:"): name for key, name in self.bindings(app).items()}
		optional = self.optionalCommands(app)
		for index, name in enumerate(optional):
			key = "NVDA+alt+h" if name == "openChatHistory" else f"NVDA+control+shift+{chr(ord('a')+index)}"
			app.bindGesture("kb:" + key, name)
			result[key] = name
		self.assertEqual(27, len(result))
		self.assertEqual(27, len(app.bindings))
		return result

	def test_all_existing_app_commands_still_reach_the_expected_handler(self):
		app, _ = self.host()
		app._runToolkitCommand = Mock()
		cases = {
			"NVDA+alt+v": ("_activateVoiceControl", ("stop", "start")),
			"NVDA+alt+m": ("_activateVoiceControl", ("unmute", "mute")),
			"NVDA+`": ("_openConversationModeSelector",),
		}
		for index, digit in enumerate("1234567890", 1):
			cases[f"control+{digit}"] = ("_readRecentChatMessage", index)
		gestures = self.bindings(app)
		for key, expected in cases.items():
			with self.subTest(key=key):
				app._runToolkitCommand.reset_mock()
				getattr(app, "script_" + gestures["kb:" + key])(None)
				app._runToolkitCommand.assert_called_once_with(None, *expected)

	def test_optional_commands_dispatch_locally_and_keep_personal_mapping_names(self):
		app, _ = self.host()
		optional = set(self.optionalCommands(app))
		self.assertEqual({
			"repeatLatestStatus", "toggleVerbosity", "togglePause", "previousHistory", "nextHistory",
			"showHistory", "clearHistory", "togglePrivacy", "showDiagnostics", "copyDiagnostics",
			"saveSupportReport", "copyLatestFullProgress", "runCompatibilitySelfTest", "openChatHistory",
		}, optional)
		for name in optional:
			with self.subTest(name=name):
				getattr(app, "script_" + name)(SimpleNamespace())
				getattr(self.plugin, "_" + name).assert_called_once_with()
		for name in ("openUsageStatistics", "openUsageCredits"):
			self.assertFalse(hasattr(app, "script_" + name))

	def test_simulated_profiles_resolve_all_commands_in_both_keyboard_layouts(self):
		app, viewer = self.host()
		defaults = self.bindings(app)
		self.assertEqual(13, len(defaults))
		self.assertIsNone(app.getScript(keyboard("NVDA+alt+h")))
		assignments = self.assignEveryCommand(app)
		for layout in ("desktop", "laptop"):
			for keys, name in assignments.items():
				with self.subTest(layout=layout, name=name):
					# Send the same identifiers with reversed modifier order and different case.
					*modifiers, key = keys.split("+")
					gesture = keyboard("+".join((*reversed(modifiers), key)).upper(), layout)
					handler = app.getScript(gesture)
					self.assertEqual(getattr(app, "script_" + name), handler)
					self.plugin.reset_mock()
					viewer.reset_mock()
					handler(gesture)
					self.assertEqual(1, len(self.plugin.mock_calls) + len(viewer.mock_calls))
					self.assertEqual("Claude Desktop Access", app.scriptCategory)
					if name == "openChatHistory":
						self.plugin._openChatHistory.assert_called_once_with()
		# Loading a different NVDA profile does not make simulated assignments into defaults.
		fresh = type(app)()
		self.focus.appModule = fresh
		self.assertEqual(13, len(fresh.bindings))
		self.assertIsNone(fresh.getScript(keyboard("NVDA+alt+h")))

	def test_legacy_user_bindings_require_a_matching_application_class_and_leave_the_profile_untouched(self):
		app, viewer = self.host()
		profile = GestureProfile()
		optional = self.optionalCommands(app)
		legacy = {f"NVDA+alt+shift+{chr(ord('a')+index)}": name
			for index, name in enumerate((*optional, "openUsageCredits", "openUsageStatistics"))}
		for keys, name in legacy.items():
			profile.assign(keys, name, owner=profile.OLD)
		original = profile.entries.copy()
		for keys in legacy:
			self.assertIsNone(profile.resolve(self.focus, keyboard(keys)))
		self.assertEqual(original, profile.entries)
		profile.assign("NVDA+alt+h", "openChatHistory")
		profile.assign("NVDA+alt+s", None)
		profile.assign("NVDA+alt+n", "toggleConversationMode")
		profile.assign("NVDA+`", None)
		saved = profile.entries.copy()
		for active in (app, type(app)()):
			self.focus.appModule = active
			self.assertEqual(active.script_openChatHistory, profile.resolve(self.focus, keyboard("alt+NVDA+H")))
			self.assertEqual(active.script_toggleConversationMode, profile.resolve(self.focus, keyboard("NVDA+alt+n")))
			self.assertIsNone(profile.resolve(self.focus, keyboard("NVDA+alt+s")))
			self.assertIsNone(profile.resolve(self.focus, keyboard("NVDA+`")))
		self.assertEqual(saved, profile.entries)
		self.assertEqual([], self.plugin.mock_calls)
		self.assertEqual([], viewer.mock_calls)

	def test_direct_profile_commands_never_follow_focus_to_notepad_a_browser_or_a_second_window(self):
		app, viewer = self.host()
		profile = GestureProfile()
		assignments = self.assignEveryCommand(app)
		for keys, name in assignments.items():
			profile.assign(keys, name)
		for keys, name in assignments.items():
			with self.subTest(name=name):
				self.focus.appModule = app
				self.focus.windowHandle = self.win.getForegroundWindow.return_value = 4
				gesture = keyboard(keys)
				gesture._claudeCommandWindow = 4
				handler = profile.resolve(self.focus, gesture)
				self.assertEqual(getattr(app, "script_" + name), handler)
				for program in ("notepad", "chrome", "msedge"):
					self.focus.appModule = SimpleNamespace(appName=program)
					self.assertIsNone(profile.resolve(self.focus, gesture))
					handler(gesture)
				self.assertIsNone(profile.resolve(None, gesture))
				self.focus.appModule = app
				self.focus.windowHandle = self.win.getForegroundWindow.return_value = 7
				handler(gesture)
				self.assertEqual([], self.plugin.mock_calls)
				self.assertEqual([], viewer.mock_calls)

	def test_all_commands_remain_silent_for_foreign_missing_and_background_focus(self):
		app, viewer = self.host()
		assigned = self.assignEveryCommand(app)
		for invalid in ("foreign", "absent", "minimized", "background", "hidden", "stale"):
			self.focus.appModule = SimpleNamespace(appName="claude") if invalid == "foreign" else app
			self.api.getFocusObject.return_value = None if invalid == "absent" else self.focus
			self.win.getWindowStyle.return_value = 0x20000000 if invalid == "minimized" else 0
			self.win.getForegroundWindow.return_value = 42 if invalid == "background" else 4
			self.win.isWindowVisible.return_value = invalid != "hidden"
			for key, name in assigned.items():
				with self.subTest(invalid=invalid, name=name):
					gesture = keyboard(key)
					if invalid == "stale":
						gesture._claudeCommandWindow = 5
					self.assertIsNone(app.getScript(gesture))
					# A personal gesture can resolve the method directly.
					getattr(app, "script_" + name)(gesture)
					self.assertEqual([], self.plugin.mock_calls)
					self.assertEqual([], viewer.mock_calls)

	def test_switching_windows_after_resolution_invalidates_default_and_personal_gestures(self):
		app, viewer = self.host()
		for key, name in self.assignEveryCommand(app).items():
			with self.subTest(name=name):
				self.focus.windowHandle = self.win.getForegroundWindow.return_value = 4
				gesture = keyboard(key)
				handler = app.getScript(gesture)
				self.assertIsNotNone(handler)
				self.focus.windowHandle = self.win.getForegroundWindow.return_value = 5
				handler(gesture)
				self.assertEqual([], self.plugin.mock_calls)
				self.assertEqual([], viewer.mock_calls)
