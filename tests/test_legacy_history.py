"""Legacy sidebar rows retain their native identity through filtering and timers."""

from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from test_claude import field, END
from test_task_progress import host
from test_log_regressions import scanner


def row(identifier, title="Same", **attrs):
	return [field("BUTTON", title, controlIdentifier_docHandle=17, controlIdentifier_ID=identifier, **attrs), END]


def history():
	return [field("DOCUMENT"), "Recents", *row(-1), *row(-2), *row(-3, "Show more"),
		"Archived chats", *row(-4), END]


class LegacyHistoryTests(unittest.TestCase):
	def setUp(self):
		self.window, self.live = 7, True
		self.calls, self.queue, self.messages = [], [], []
		self.fields = history()
		self.root = Obj(role="document")
		self.rows = {}
		for key in (-1, -2, -3, -4):
			self.rows[key] = Obj(
				name="Show more" if key == -3 else "Same", role="button", IA2UniqueID=key,
				parent=self.root, states=(), setFocus=lambda key=key: self.calls.append(("focus", key)),
				doAction=lambda key=key: self.calls.append(("open", key)),
			)
		self.buffer = Obj(
			rootNVDAObject=self.root, getNVDAObjectFromIdentifier=lambda doc, node: self.rows[node],
			makeTextInfo=lambda where: Obj(getTextWithFields=lambda: list(self.fields)),
		)
		self.plugin = host.GlobalPlugin.__new__(host.GlobalPlugin)
		self.plugin._activitySession = (7, "/epitaxy/local_one")
		self.plugin._conversationMode = "code"
		self.plugin._buffer = self.buffer
		self.plugin._conversationWindowHandleFrom = lambda obj, buffer: 7
		self.plugin._activitySessionCurrent = lambda buffer: self.live
		self.plugin._activityText = lambda text: text
		self.plugin._pendingChatHistoryAction = None
		self.plugin._pendingChatHistoryExpansion = None
		self.plugin._chatHistoryExpansionTimer = None
		def later(delay, fn, *args):
			callback = lambda: fn(*args)
			self.queue.append(callback)
			return Obj(Stop=lambda: self.queue.remove(callback))
		for p in (
			patch.object(host, "_focusedWindow", lambda: self.window),
			patch.object(host, "freshObject", lambda obj: obj),
			patch.object(host, "liveSessionDocument", lambda root: ("/epitaxy/local_one", "")),
			patch.object(host.wx, "CallLater", later), patch.object(host.ui, "message", self.messages.append),
		):
			p.start()
			self.addCleanup(p.stop)
		self.context = self.plugin._historyContext("code")
		self.recent, self.archived, self.loaded = self.plugin._refreshChatHistoryData(self.context)

	def test_duplicate_titles_do_not_merge_or_target_an_article_or_another_section(self):
		self.assertTrue(self.loaded)
		self.assertEqual(2, len(self.recent))
		self.assertEqual(1, len(self.archived))
		self.assertEqual(["Same", "Same (2)"], host.ChatHistoryDialog._labels(self.recent))
		self.fields = [field("DOCUMENT"), field("SECTION", **{"IAccessible2::attribute_xml-roles": "article"}),
			"Archived chats", *row(-9), END, *history()[1:]]
		for entry in (self.recent[1], self.archived[0]):
			self.plugin._performChatHistoryAction(entry, "open", self.context)
		self.assertEqual([("open", -2), ("open", -4)], self.calls)

	def test_dialog_selection_uses_the_filtered_index_not_the_displayed_name(self):
		dialog = host.ChatHistoryDialog.__new__(host.ChatHistoryDialog)
		dialog._recent, dialog._archived = self.recent, self.archived
		dialog.recentList = Obj(GetSelection=lambda: 1)
		dialog.archivedList = Obj(GetSelection=lambda: 0)
		with patch.object(host.wx.Window, "FindFocus", lambda: dialog.recentList):
			self.assertIs(self.recent[1], dialog.selectedEntry())
		with patch.object(host.wx.Window, "FindFocus", lambda: dialog.archivedList):
			self.assertIs(self.archived[0], dialog.selectedEntry())
			dialog._archived = ()
			self.assertIsNone(dialog.selectedEntry())

	def test_recycled_row_or_changed_source_cannot_receive_a_late_action(self):
		entry = self.archived[0]
		for changed in (
			["Recents", *row(-4)], ["Archived chats", *row(-4, "Renamed")],
			["Archived chats", *row(-4), *row(-4)], ["Archived chats", *row(-4, states={"invisible"})],
			["Archived chats", *row(None)], ["Archived chats", *row(-5)],
			["Archived chats", field("section", landmark="main"), *row(-4), END],
			["Archived chats", field("article"), *row(-4), END],
		):
			self.fields = changed
			self.plugin._performChatHistoryAction(entry, "open", self.context)
		self.assertFalse(self.calls)

	def test_live_visibility_native_ancestry_and_name_are_required(self):
		obj = self.rows[-1]
		for attribute, value in (
			("states", {"invisible"}), ("states", {"unavailable"}), ("states", {"defunct"}),
			("IA2UniqueID", -9), ("name", "Renamed"), ("parent", Obj(role="article", parent=self.root)),
			("parent", Obj(role="document", parent=self.root)),
		):
			with patch.object(obj, attribute, value):
				self.plugin._performChatHistoryAction(self.recent[0], "open", self.context)
		self.assertFalse(self.calls)
		obj.states = {"offscreen"}
		self.plugin._performChatHistoryAction(self.recent[0], "open", self.context)
		self.assertEqual([("open", -1)], self.calls)

	def test_waiting_for_popup_close_never_acts_after_a_context_change(self):
		for change in ("window", "session", "cancel", "buffer"):
			self.plugin._queueChatHistoryAction(self.archived[0], "open", self.context)
			self.plugin._chatHistoryClosed()
			self.assertEqual(1, len(self.queue))
			if change == "window":
				self.window = 8
			elif change == "session":
				self.live = False
			elif change == "cancel":
				self.plugin._pendingChatHistoryAction = None
			else:
				self.plugin._buffer = Obj(**vars(self.buffer))
			self.queue.pop()()
			self.window, self.live, self.plugin._buffer = 7, True, self.buffer
		self.assertFalse(self.calls or self.messages)

	def test_expansion_binds_the_only_recents_loader_and_aborts_outside_claude(self):
		page = host.LegacyHistoryScan.fromFields(self.fields)
		self.assertEqual((17, -3), page.more.identifier)
		ambiguous = ["Recents", *row(-3, "Show more"), *row(-6, "Show more")]
		self.assertIsNone(host.LegacyHistoryScan.fromFields(ambiguous).more)
		self.plugin._chatHistoryMoreAvailable = {"code": True}
		self.plugin._recentHistoryMoreEntries = {"code": page.more}
		self.plugin._unifiedRecentCounts = {"code": 2}
		self.plugin._chatHistoryScanGenerations = {"code": 1}
		self.plugin._startChatHistoryExpansion("code")
		self.window = None
		self.queue.pop()()
		self.assertFalse(self.calls or self.queue)

	def test_shift_f10_cannot_focus_another_rows_action_or_fire_after_switch(self):
		button = self.rows[-1]
		button.parent = Obj(role="grouping", firstChild=button, parent=self.root)
		action = Obj(role="button", name="Archive chat", parent=button.parent,
			setFocus=lambda: self.calls.append("focus"), doAction=lambda: self.calls.append("archive"))
		button.next = self.rows[-2]
		self.rows[-2].next = action
		self.plugin._performChatHistoryAction(self.recent[0], "focusActions", self.context)
		self.assertEqual([("focus", -1)], self.calls)
		button.next = action
		self.live = False
		self.queue.pop()()
		self.assertEqual([("focus", -1)], self.calls)
		self.live = True
		self.plugin._performChatHistoryAction(self.recent[0], "focusActions", self.context)
		self.assertEqual([("focus", -1), ("focus", -1), "focus"], self.calls)

	def test_poller_excludes_article_titles_and_preserves_duplicate_positions(self):
		h, clock = scanner()
		data = [field("DOCUMENT"), field("ARTICLE"), "Recents", *row(-9, "Artifact"), END, *history()[1:]]
		h.scan(data)
		clock.value += .4
		h.scan(data)
		self.assertEqual(("Same", "Same"), h._chatHistoryCaches["claude"])
		self.assertEqual(("Same",), h._archivedChatHistoryCaches["claude"])
		self.assertEqual((17, -3), h._recentHistoryMoreEntries["claude"].identifier)


if __name__ == "__main__":
	unittest.main()
