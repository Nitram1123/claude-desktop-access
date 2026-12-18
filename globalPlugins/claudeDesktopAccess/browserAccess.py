"""Recognize nested Chromium pages and track native load events without reading page text."""

import re
from urllib.parse import urlsplit


def isDesktopShell(url):
	"""Electron can wrap Claude's primary document inside a local index page."""
	try:
		location = urlsplit(url or "")
		return location.scheme == "file" and not location.netloc and location.path.casefold().endswith("/index.html")
	except ValueError:
		return False


def embeddedDocument(obj, documentUrl, ancestors=None):
	"""Return the innermost document only when it is nested inside another one."""
	document = None
	current = obj
	parents = reversed(ancestors) if ancestors is not None else None
	for _ in range(40):
		if current is None:
			break
		role = getattr(current, "role", None)
		if str(getattr(role, "name", role)).casefold() == "document":
			if document is not None:
				return None if current is document or isDesktopShell(documentUrl(current)) else document
			document = current
		current = next(parents, None) if parents is not None else getattr(current, "parent", None)
	return None


def browserObjectId(obj):
	"""Use the provider's stable key. Never key a page by its title or URL."""
	handle = getattr(obj, "windowHandle", None)
	if not handle:
		return None
	unique = getattr(obj, "IA2UniqueID", None)
	if unique:
		return handle, "IA2", unique
	element = getattr(obj, "UIAElement", None)
	if element is not None:
		runtime = element.GetRuntimeId()
		if runtime:
			return handle, "UIA", tuple(runtime)
	return None


def progressPercent(value):
	"""Accept only a numeric progress-bar value, with or without a percent sign."""
	match = re.fullmatch(r"(100|[0-9]{1,2})\s*%?", str(value if value is not None else "").strip())
	return int(match[1]) if match else None


class BrowserLoad:
	"""One load per focused page. Only the matching native event can finish it."""

	def __init__(self):
		self.reset()

	def reset(self, page=None):
		self.page = page
		self.loading = False
		self.busySeen = False
		self.bar = None
		self.percent = None

	def observe(self, page, busy, bar=None, percent=None):
		if page is None or page != self.page:
			return None
		if bar is not None:
			if percent is None or self.bar is not None and self.bar != bar:
				return None
			if percent == 100 and self.bar is None and not busy:
				# A completed bar may belong to a page that loaded before focus.
				return None
			self.bar = bar
			self.percent = percent
		if busy or bar is not None and percent < 100:
			self.busySeen |= busy
			if not self.loading:
				self.loading = True
				return "start"
		elif self.loading and (self.busySeen or percent == 100):
			self.reset(page)
			return "complete"
		return None
