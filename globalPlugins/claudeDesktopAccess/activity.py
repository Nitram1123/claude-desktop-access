"""Filter activity sources, keeping navigation available to the chat list."""

from .claudeAdapter import roleName

IA2 = "IAccessible2::attribute_"


def fieldRole(field):
	return roleName(field.get(IA2 + "xml-roles") or field.get("role"))


def _navigation(role, classes):
	return role in ("navigation", "complementary") or "dframe-sidebar" in classes


def activityFields(fields):
	"""Yield (item, sidebar) pairs. Never descend into an embedded document."""
	depth = blocked = sidebar = 0
	for item in fields:
		command = getattr(item, "command", "")
		if command == "controlStart":
			depth += 1
			if not blocked:
				field = item.field or {}
				role = fieldRole(field)
				if depth > 1 and (role == "document" or roleName(field.get("role")) == "document"):
					blocked = depth
				elif not sidebar and (
					_navigation(role, str(field.get(IA2 + "class", "")).split())
					or _navigation(roleName(field.get("landmark")), ())
				):
					sidebar = depth
		if not blocked:
			yield item, bool(sidebar)
		if command == "controlEnd" and depth:
			if blocked == depth:
				blocked = 0
			if sidebar == depth:
				sidebar = 0
			depth -= 1
