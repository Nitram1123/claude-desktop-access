"""Keep legacy sidebar destinations tied to their section and native row."""

from collections import namedtuple

from .activity import activityFields
from .claudeAdapter import _ariaRole, nativeClasses, roleName
from .core import chatActionMatches, isChatHistoryConversationBoundary, isChatHistoryInterfaceText
from .sessionActions import children, usable


HistoryEntry = namedtuple("HistoryEntry", "title source identifier role name target sidebar")
_IA2 = "IAccessible2::attribute_"
_EXCLUDED = {"article", "feed", "main", "textbox", "editabletext", "menu", "toolbar"}
_RECENT = {"recents", "recent chats", "chats"}


def _text(value):
	return " ".join(str(value or "").split())


def _identifier(field):
	try:
		doc, node = int(field["controlIdentifier_docHandle"]), int(field["controlIdentifier_ID"])
		return (doc, node) if doc and node else None
	except (KeyError, TypeError, ValueError, OverflowError):
		return None


class LegacyHistoryScan:
	"""Read only old Recents/Archived sections without searching the transcript."""

	def __init__(self):
		self.recent, self.archived = [], []
		self.seen = set()
		self.section = ""
		self._depth = self._sectionDepth = self._blocked = self._buttonDepth = 0
		self._sidebar = False
		self._heading = 0
		self._more = []

	@property
	def more(self):
		return self._more[0] if len(self._more) == 1 and self._more[0].identifier else None

	def _marker(self, text):
		key = text.casefold()
		if key in _RECENT or key == "archived chats":
			self.section = "recent" if key in _RECENT else "archived"
			self.seen.add(self.section)
			self._sectionDepth = self._heading - 1 if self._heading else self._depth
		elif (self._heading and key) or key in ("pinned", "projects", "agents") or isChatHistoryConversationBoundary(key):
			self.section = ""

	def observe(self, item, sidebar):
		if self._sidebar and not sidebar:
			self.section = ""
		self._sidebar = sidebar
		if isinstance(item, str):
			if not self._blocked:
				if self._buttonDepth:
					self._parts.append(item)
				elif sidebar or self.section or self._heading or len(item) < 40:
					self._marker(_text(item))
			return
		command = getattr(item, "command", "")
		if command == "controlStart":
			self._depth += 1
			if self._blocked:
				return
			field = item.field or {}
			role = roleName(field.get("role"))
			aria = roleName(field.get(_IA2 + "xml-roles"))
			landmark = roleName(field.get("landmark"))
			if (
				role in _EXCLUDED or aria in _EXCLUDED or landmark == "main"
				or self._depth > 1 and "document" in (role, aria)
				or role == "landmark" and _text(field.get("name")).casefold() in ("main", "main content")
			):
				self._blocked = self._depth
				self.section = ""
			elif self._buttonDepth:
				return
			elif role == "heading" or aria == "heading":
				self._heading = self._depth
				self._marker(_text(field.get("name")))
			elif role in ("button", "link"):
				self._buttonDepth = self._depth
				self._field, self._parts = field, []
		elif command == "controlEnd" and self._depth:
			if self._blocked == self._depth:
				self._blocked = 0
			if self._buttonDepth == self._depth:
				self._buttonDepth = 0
				self._finishButton()
			if self._heading == self._depth:
				self._heading = 0
			if self._sectionDepth == self._depth:
				self.section = ""
			self._depth -= 1

	def _finishButton(self):
		field = self._field
		states = {roleName(state) for state in field.get("states") or ()}
		if field.get("isHidden") or states.intersection(("unavailable", "invisible", "defunct")):
			return
		name = _text(field.get("name"))
		title = _text("".join(self._parts)) or name
		key = title.casefold()
		if not self.section:
			if self._sidebar and (key in _RECENT or key == "archived chats"):
				self._marker(title)
				self._sectionDepth = self._depth - 1
			return
		if isChatHistoryConversationBoundary(title) or isChatHistoryConversationBoundary(name):
			self.section = ""
			return
		if not key or key in _RECENT or key in (
			"archived chats", "open profile menu", "new chat", "view activity",
			"close", "cancel", "done", "delete", "unarchive", "pin chat", "unpin chat", "archive chat",
		) or key.startswith(("delete ", "unarchive ")):
			return
		role = roleName(field.get("role"))
		target = _text(field.get(_IA2 + "href") or field.get("href"))
		entry = HistoryEntry(title, self.section, _identifier(field), role, name, target, self._sidebar)
		if key == "show more" and self.section == "recent" and role == "button":
			self._more.append(entry)
		elif not isChatHistoryInterfaceText(title):
			getattr(self, self.section).append(entry)

	@classmethod
	def fromFields(cls, fields):
		result = cls()
		for item, sidebar in activityFields(fields):
			result.observe(item, sidebar)
		return result

	def resolve(self, entry, buffer, refresh):
		"""Map the exact retained field back to one current, enabled native row."""
		if not isinstance(entry, HistoryEntry) or not entry.identifier:
			return None
		matches = [row for rows in (self.recent, self.archived, self._more) for row in rows
			if row.identifier == entry.identifier]
		if matches != [entry] or entry in self._more and entry != self.more:
			return None
		obj = buffer.getNVDAObjectFromIdentifier(*entry.identifier)
		if obj is None:
			return None
		obj = refresh(obj)
		if not usable(obj, allowOffscreen=True) or roleName(obj.role) != entry.role:
			return None
		if getattr(obj, "treeInterceptor", buffer) is not buffer:
			return None
		identifier = getattr(buffer, "getIdentifierFromNVDAObject", None)
		if identifier and tuple(identifier(obj)) != entry.identifier:
			return None
		if getattr(obj, "IA2UniqueID", entry.identifier[1]) != entry.identifier[1]:
			return None
		if entry.target and _text(getattr(obj, "value", None)) != entry.target:
			return None
		name = _text(getattr(obj, "name", None))
		if not name and not entry.name:
			nodes = children(obj)
			if not nodes or any(roleName(node.role) != "statictext" for node in nodes):
				return None
			name = _text("".join(str(node.name or "") for node in nodes))
		if name != (entry.name or entry.title):
			return None
		parent = getattr(obj, "parent", None)
		sidebar = False
		for _ in range(32):
			if parent is None:
				break
			if parent == buffer.rootNVDAObject:
				return obj if sidebar or not entry.sidebar else None
			role, aria = roleName(parent.role), roleName(_ariaRole(parent))
			if role in _EXCLUDED or aria in _EXCLUDED or "document" in (role, aria):
				break
			if (
				aria in ("navigation", "complementary") or "dframe-sidebar" in nativeClasses(parent)
				or roleName(getattr(parent, "landmark", "")) in ("navigation", "complementary")
			):
				sidebar = True
			parent = getattr(parent, "parent", None)
		return None


def rowAction(chatButton, refresh):
	"""Find an action to focus, never activate, beside just this chat."""
	container = getattr(chatButton, "parent", None)
	for _ in range(2):
		if container is None or roleName(container.role) in ("document", "article", "feed", "main", "list"):
			return None
		nodes = children(container)
		if not nodes:
			return None
		pending, seen, selected, matches = list(nodes), {}, 0, {}
		while pending and len(seen) < 32:
			obj = pending.pop()
			if id(obj) in seen:
				return None
			seen[id(obj)] = obj
			if obj == chatButton:
				selected += 1
				continue
			role = roleName(obj.role)
			if role in ("link", "document", "article", "feed", "listitem", "main"):
				return None
			if role == "button":
				action = next((key for key in ("pin", "archive") if chatActionMatches(key, obj.name)), None)
				if not action or action in matches:
					return None
				matches[action] = obj
			elif role not in ("statictext", "graphic"):
				items = children(obj)
				if not items and getattr(obj, "firstChild", None) is not None:
					return None
				pending.extend(items)
		if pending or selected != 1:
			return None
		if matches:
			action = "pin" if "pin" in matches else "archive"
			button = refresh(matches[action])
			if roleName(button.role) == "button" and usable(button, allowOffscreen=True) and chatActionMatches(action, button.name):
				return button
			return None
		container = getattr(container, "parent", None)
	return None
