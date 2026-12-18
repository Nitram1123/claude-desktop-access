"""Verify the actual foreground window before dispatching a Claude command."""


def foregroundWindowFor(obj):
	"""Return the owning HWND only while the focused window is still active."""
	import winUser
	try:
		handle = getattr(obj, "windowHandle", None)
		if not handle:
			return None
		root = winUser.getAncestor(handle, winUser.GA_ROOT)
		if not root or root != winUser.getForegroundWindow() or not winUser.isWindowVisible(root):
			return None
		if winUser.getWindowStyle(root) & 0x20000000:  # WS_MINIMIZE
			return None
		return winUser.getAncestor(root, winUser.GA_ROOTOWNER) or root
	except (AttributeError, OSError, RuntimeError):
		return None
