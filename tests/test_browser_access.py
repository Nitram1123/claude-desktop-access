"""Exercise embedded page notifications without opening a browser or loading NVDA."""

import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


PLUGIN = Path(__file__).resolve().parents[1] / "globalPlugins/claudeDesktopAccess"
spec = importlib.util.spec_from_file_location("browserAccess", PLUGIN / "browserAccess.py")
browser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(browser)


def obj(role, identifier, parent=None, name="", value=""):
	return SimpleNamespace(
		role=role, IA2UniqueID=identifier, parent=parent, name=name, value=value,
		states=set(), windowHandle=7, claude=True,
	)


def documentUrl(item):
	return item.value


class BrowserTests(unittest.TestCase):
	def setUp(self):
		self.shell = obj("document", 1, value="file:///C:/Claude/index.html")
		self.chat = obj("document", 2, self.shell, value="https://claude.ai/epitaxy/local_one")
		self.page = obj("document", 3, self.chat, name="Page A")
		self.other = obj("document", 4, self.chat, name="Page A")
		self.load = browser.BrowserLoad()
		self.load.reset("page")

	def test_titles_never_identify_a_browser_and_local_shell_is_not_a_page(self):
		for title in ("Fix browser issue - Claude", "WebView preview", "Navigateur", "Browser"):
			self.chat.name = title
			self.assertIsNone(browser.embeddedDocument(self.chat, documentUrl))
			self.assertIsNone(browser.embeddedDocument(obj("button", 5, self.chat), documentUrl))
		self.assertIs(self.page, browser.embeddedDocument(obj("button", 6, self.page), documentUrl))
		self.assertIs(self.page, browser.embeddedDocument(self.page, documentUrl, [self.shell, self.chat]))

	def test_recreated_objects_use_provider_identity_without_page_text(self):
		identity = browser.browserObjectId(self.page)
		self.page.name = "New name"
		self.assertEqual(identity, browser.browserObjectId(self.page))
		self.assertNotEqual(identity, browser.browserObjectId(self.other))
		self.assertIsNone(browser.browserObjectId(obj("document", 0)))
		self.page.IA2UniqueID = None
		self.page.UIAElement = SimpleNamespace(GetRuntimeId=lambda: [5, 6])
		self.assertEqual((7, "UIA", (5, 6)), browser.browserObjectId(self.page))

	def test_busy_document_has_no_elapsed_timeout_or_cross_document_completion(self):
		self.assertEqual("start", self.load.observe("page", True))
		self.assertIsNone(self.load.observe("page", True))
		self.assertIsNone(self.load.observe("other", False))
		self.assertIsNone(self.load.observe("page", True, "bar", 100))
		self.assertTrue(self.load.loading)
		self.assertEqual("complete", self.load.observe("page", False))
		self.assertIsNone(self.load.observe("page", False))

	def test_keep_initial_value_and_require_the_same_bar(self):
		self.assertEqual(0, browser.progressPercent(0))
		self.assertEqual(47, browser.progressPercent("47 %"))
		for invalid in ("47 of 100", "-1%", "https://example.org/", None, "101%", "47% complete"):
			self.assertIsNone(browser.progressPercent(invalid))
		self.assertIsNone(self.load.observe("page", False, "bar", 100))
		self.assertEqual("start", self.load.observe("page", False, "bar", 47))
		self.assertEqual(47, self.load.percent)
		self.assertIsNone(self.load.observe("page", False, "other", 100))
		self.assertIsNone(self.load.observe("page", False))
		self.assertEqual("complete", self.load.observe("page", False, "bar", 100))

	def test_plugin_respects_pause_preferences_live_window_and_focused_page(self):
		tree = ast.parse((PLUGIN / "__init__.py").read_text(encoding="utf-8"))
		methods = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
			and node.name in ("_observeEmbeddedBrowserLoad", "_updateEmbeddedBrowserFocus")]
		spoken = []
		settings = {"speech": True, "braille": True, "announceEmbeddedBrowserProgress": True}
		self.foreground = 7
		self.focus = self.page
		env = dict(
			Role=SimpleNamespace(PROGRESSBAR="progressbar", DOCUMENT="document"), State=SimpleNamespace(BUSY="busy"),
			api=SimpleNamespace(getFocusObject=lambda: self.focus, getFocusAncestors=lambda: [self.shell, self.chat]),
			_isClaudeObject=lambda item: item.claude, _isDefunctObject=lambda item: False,
			foregroundWindowFor=lambda item: item.windowHandle if self.foreground == item.windowHandle else None,
			embeddedDocument=browser.embeddedDocument, browserObjectId=browser.browserObjectId,
			progressPercent=browser.progressPercent, nativeDocumentUrl=documentUrl, _settings=lambda: settings,
			_=lambda text: text, _send=lambda message, *args, **kwargs: spoken.append(message),
		)
		exec(compile(ast.Module(body=methods, type_ignores=[]), "browser-events", "exec"), env)
		plugin = type("Plugin", (), {method.name: env[method.name] for method in methods})()
		plugin._browserLoad = self.load
		plugin._paused = True
		observe = plugin._observeEmbeddedBrowserLoad
		self.page.states.add("busy")
		observe(self.page)
		plugin._paused = False
		settings["announceEmbeddedBrowserProgress"] = False
		observe(self.page)
		settings["announceEmbeddedBrowserProgress"] = True
		self.foreground = 8
		observe(self.page)
		self.foreground = 7
		self.page.claude = False
		observe(self.page)
		self.page.claude = True
		self.assertEqual([], spoken)
		observe(self.page)
		observe(self.other)
		self.focus = self.other
		self.page.states.clear()
		observe(self.page)
		self.assertEqual(["Loading page"], spoken)
		bar = obj("progressbar", 5, self.other, value="47%")
		observe(bar)
		self.assertEqual(47, self.load.percent)
		bar.value = "100%"
		observe(bar)
		observe(bar)
		self.assertEqual(["Loading page", "Loading page", "Loading complete"], spoken)
