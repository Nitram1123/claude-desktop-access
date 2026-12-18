"""One set of live eligibility checks for Claude navigation and speech controls."""
from dataclasses import dataclass

from .claudeAdapter import _ariaRole, composerControls, isCodeDocument, nativeClasses, nativeNavigationKind, navigationKind, roleName
from .core import voiceControlKind
from .sessionActions import freshObject, liveSessionDocument, usable


@dataclass(frozen=True)
class View:
	window: int
	root: object
	route: str

	def matches(self, window):
		if not self.route or self.window != window:
			return False
		try:
			return liveSessionDocument(self.root)[0] == self.route and usable(self.root, allowOffscreen=True)
		except Exception:
			# The original provider disappears when Chromium rebuilds the page.
			return False


@dataclass(frozen=True)
class Target:
	obj: object
	kind: str
	name: str
	role: str

	def resolve(self, root, editor=None, refresh=freshObject):
		"""Recheck the label, role and membership after the picker closes."""
		obj = refresh(self.obj)
		if (not usable(obj, allowOffscreen=True) or roleName(obj.role) != self.role
			or (obj.name or "") != self.name or not inDocument(obj, root)):
			return None
		if self.kind == "Composer":
			return obj if obj in composerControls(root, editor) else None
		return obj if controlKind(obj, isCodeDocument(root)) == self.kind else None


def inDocument(obj, root, requireComposer=False):
	"""Do not cross an embedded document, a message or another window."""
	composer = False
	for _ in range(36):
		if obj is None:
			break
		role = roleName(getattr(obj, "role", None))
		if role == "document":
			return obj == root and (composer or not requireComposer)
		if role == "article" or _ariaRole(obj) in ("feed", "article", "dialog", "alertdialog"):
			break
		if requireComposer and "rounded-composer" in nativeClasses(obj):
			composer = True
		obj = getattr(obj, "parent", None)
	return False


def controlKind(obj, codeDocument):
	role = roleName(getattr(obj, "role", None))
	if role not in ("tab", "link", "button", "menubutton", "radiobutton") or not usable(obj, allowOffscreen=True):
		return ""
	kind = nativeNavigationKind(obj)
	if kind or codeDocument:
		return kind
	# Legacy Chat has plain tabs and toolbar buttons. A matching link in a page
	# is not sufficient evidence for a sidebar action.
	if role == "tab":
		return navigationKind(obj.name, role)
	parent = getattr(obj, "parent", None)
	for _ in range(12):
		if parent is None or _ariaRole(parent) in ("article", "document", "feed"):
			break
		if _ariaRole(parent) in ("toolbar", "navigation") or {"rounded-composer", "dframe-sidebar"} & nativeClasses(parent):
			return navigationKind(obj.name, role)
		parent = getattr(parent, "parent", None)
	return ""


def voiceControl(controls, wantedKinds, root):
	"""Allow legacy names only in the verified, unique composer button group."""
	candidate = None
	for control in controls:
		role = roleName(control.role)
		if role not in ("togglebutton", "button") or not usable(control):
			continue
		kind = voiceControlKind(control.name)
		if kind == "mute" and role == "togglebutton" and any(
			roleName(state) in ("pressed", "checked") for state in getattr(control, "states", ())
		):
			kind = "unmute"
		if kind in wantedKinds:
			# Unwrapped editors can still offer an explicit choice. Never
			# start audio automatically on an unverified ancestor's button.
			if candidate or not inDocument(control, root, requireComposer=True):
				return None, ""
			candidate = (control, kind)
	return candidate or (None, "")
