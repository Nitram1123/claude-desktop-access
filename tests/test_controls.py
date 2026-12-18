"""Regression checks for live Claude controls and queued, focus-sensitive work."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from test_claude import controls, node
from test_task_progress import loadPlugin


class AnnouncementPreviewTests(unittest.TestCase):
	def test_preview_reads_the_selected_template(self):
		host = loadPlugin()
		panel = Mock()
		panel._selectedPreview.return_value = ("working", "announcementWorking", "Working", "Processing")
		panel._announcementEdits = {"announcementWorking": "{activity} / {message}"}
		host.ClaudeDesktopAccessSettingsPanel._onPreviewSelectedSpeech(panel, None)
		panel._storeCurrentAnnouncementEdit.assert_called_once_with()
		host.speech.speakMessage.assert_called_once_with("Working / Processing")


class ControlTests(unittest.TestCase):
	def setUp(self):
		self.editor = node("editabletext", "", classes="ProseMirror", IA2Attributes={"class": "ProseMirror", "id": "box"})
		self.button = node("button", "Start voice mode", states=set())
		self.wrapper = node("section", "", self.editor, self.button, classes="rounded-composer")
		self.root = node("document", "", self.wrapper, value="https://claude.ai/new")

	def voice(self, *buttons):
		return controls.voiceControl(buttons, ("start", "stop", "mute", "unmute"), self.root)

	def test_voice_requires_unique_available_composer_control(self):
		self.assertEqual((self.button, "start"), self.voice(self.button))
		other = node("button", self.button.name, parent=self.wrapper)
		self.assertEqual((None, ""), self.voice(self.button, other))
		for state in ("offscreen", "unavailable", "invisible", "defunct"):
			self.button.states = {state}
			self.assertEqual((None, ""), self.voice(self.button))

	def test_voice_ignores_nested_or_unverified_homonyms(self):
		for role in ("document", "article", "feed", "dialog", "alertdialog"):
			nested = node(role, "", self.button, parent=self.wrapper)
			self.assertIs(self.button.parent, nested)
			self.assertEqual((None, ""), self.voice(self.button))
		self.button.parent = self.root
		self.assertEqual((None, ""), self.voice(self.button))

	def test_pressed_microphone_toggle_exposes_the_opposite_action(self):
		self.button.role = "togglebutton"
		self.button.name = "Mute mic"
		self.button.states = {"pressed"}
		self.assertEqual((self.button, "unmute"), self.voice(self.button))

	def test_navigation_revalidates_renamed_hidden_and_detached_buttons(self):
		target = controls.Target(self.button, "Composer", self.button.name, self.button.role)
		def lookup():
			return target.resolve(self.root, self.editor, refresh=lambda obj: obj)
		self.assertIs(self.button, lookup())
		self.button.name = "Other"
		self.assertIsNone(lookup())
		self.button.name = target.name
		self.button.states = {"invisible"}
		self.assertIsNone(lookup())
		self.button.states.clear()
		self.button.parent = node("document", "foreign")
		self.assertIsNone(lookup())

	def test_view_rejects_another_window_route_and_disconnected_provider(self):
		url = "https://claude.ai/epitaxy/local_one"
		self.root.IAccessibleObject = SimpleNamespace(accValue=lambda _: url, accName=lambda _: "test")
		view = controls.View(42, self.root, "/epitaxy/local_one")
		self.assertTrue(view.matches(42))
		self.assertFalse(view.matches(43))
		url += "?tab=test"
		self.assertTrue(view.matches(42))
		url = "https://claude.ai/epitaxy/local_two"
		self.assertFalse(view.matches(42))
		self.root.IAccessibleObject.accValue = Mock(side_effect=OSError)
		self.assertFalse(view.matches(42))


class DeferredActionTests(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.host = loadPlugin()

	def setUp(self):
		self.plugin = object.__new__(self.host.GlobalPlugin)
		self.plugin._activitySession = "a"
		self.plugin._schedulePoll = Mock()
		self.window = 14
		for attr, value in (("_focusedWindow", lambda: self.window), ("_activePluginInstance", self.plugin)):
			context = patch.object(self.host, attr, value)
			context.start()
			self.addCleanup(context.stop)

	def test_enter_only_schedules_inspection_in_the_original_session(self):
		for handle, session in ((None, "a"), (23, "a"), (14, "b"), (14, "a")):
			self.plugin._promptSubmissionGestureQueued = True
			self.plugin._beginPromptSubmissionFromGesture(handle, session)
			self.assertFalse(self.plugin._promptSubmissionGestureQueued)
		self.plugin._schedulePoll.assert_called_once_with(50, requestInspection=True)

	def test_dialog_callback_after_alt_tab_or_switch_never_takes_focus(self):
		p = self.plugin
		dialog = Mock()
		with patch.object(self.host, "foregroundWindowFor", return_value=14), patch.object(self.host, "freshObject") as refresh:
			for window, session in ((None, "a"), (16, "a"), (14, "b")):
				self.window, p._popupSession = window, session
				p._pendingPopupDialog = dialog
				p._focusPopupDialog()
				self.assertIsNone(p._pendingPopupDialog)
		refresh.assert_not_called()
		dialog.setFocus.assert_not_called()

	def test_dialog_cannot_replace_newer_modal_or_follow_a_stale_route(self):
		p = self.plugin
		p._buffer = object()
		p._popupSession = "a"
		with patch.object(self.host, "foregroundWindowFor", return_value=14), patch.object(self.host, "freshObject") as refresh:
			for current, modal in ((True, object()), (False, None)):
				p._pendingPopupDialog = Mock()
				p._activitySessionCurrent = lambda buffer: current
				p._popupDialogFromObject = lambda focus: modal
				p._focusPopupDialog()
		refresh.assert_not_called()

	def test_foreign_input_does_not_dispatch_or_claim_a_gesture(self):
		self.window = None
		self.plugin._cancelMessageReview = Mock()
		gesture = SimpleNamespace(identifiers=("kb:enter",))
		self.assertTrue(self.plugin._observeInputGesture(gesture))
		self.assertFalse(hasattr(gesture, "_claudeCommandWindow"))
		self.plugin._cancelMessageReview.assert_not_called()
		self.plugin._schedulePoll.assert_not_called()

	def test_background_live_regions_always_reach_nvda_unmodified(self):
		self.plugin._appFocusState = False
		callback = Mock()
		self.plugin.event_liveRegionChange(object(), callback)
		callback.assert_called_once_with()

	def test_empty_search_does_not_invite_opening_a_missing_result(self):
		for dialog in (self.host.ClaudeNavigator,):
			picker = SimpleNamespace(items=[("Session", object())], visible=[], truncated=False,
				results=Mock(), search=Mock(), status=Mock())
			picker.results.GetSelection.return_value = -1
			picker.search.GetValue.return_value = "missing"
			with patch("builtins._", lambda text: text, create=True):
				dialog.filter(picker)
			self.assertFalse(picker.visible)
			self.assertIn("No matching", picker.status.SetLabel.call_args.args[0])
			picker.results.SetSelection.assert_not_called()
