"""Read and validate live Claude objects before acting on them."""
from types import SimpleNamespace

from .claudeAdapter import _ariaProperty, roleName, sessionDocument


def liveSessionDocument(root):
	"""Read the provider now: NVDA's cached document URL can lag SPA navigation."""
	if root is None or roleName(getattr(root, "role", None)) != "document":
		return "", ""
	acc = getattr(root, "IAccessibleObject", None)
	if acc is not None:
		value, name = acc.accValue(0), acc.accName(0)
	else:
		import UIAHandler
		element = root.UIAElement
		name = element.GetCurrentPropertyValue(UIAHandler.UIA_NamePropertyId)
		value = ""
		for propertyId in (UIAHandler.UIA_ValueValuePropertyId, UIAHandler.UIA_LegacyIAccessibleValuePropertyId):
			candidate = element.GetCurrentPropertyValue(propertyId)
			if isinstance(candidate, str) and candidate.startswith("https://claude.ai/"):
				value = candidate
				break
	return sessionDocument(SimpleNamespace(role="document", value=value, name=name))


def freshObject(obj):
	"""New wrapper/cache for the same native object, without changing focus."""
	if getattr(obj, "IAccessibleObject", None) is not None:
		from NVDAObjects.IAccessible import IAccessible
		return IAccessible(IAccessibleObject=obj.IAccessibleObject,
			IAccessibleChildID=getattr(obj, "IAccessibleChildID", 0), windowHandle=obj.windowHandle)
	from NVDAObjects.UIA import UIA
	import UIAHandler
	return UIA(UIAElement=obj.UIAElement.BuildUpdatedCache(UIAHandler.handler.baseCacheRequest), windowHandle=obj.windowHandle)


def usable(obj, allowOffscreen=False):
	if obj is None:
		return False
	states = {roleName(state) for state in (getattr(obj, "states", ()) or ())}
	return (
		not states.intersection(("unavailable", "invisible", "defunct"))
		and (allowOffscreen or "offscreen" not in states)
		and _ariaProperty(obj, "disabled") != "true"
	)


def children(obj, limit=20):
	result, seen = [], {}
	child = getattr(obj, "firstChild", None)
	while child is not None and len(result) < limit:
		if id(child) in seen:
			return ()
		seen[id(child)] = child
		result.append(child)
		child = getattr(child, "next", None)
	return tuple(result) if child is None else ()
