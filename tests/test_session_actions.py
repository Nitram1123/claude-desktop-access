"""Live session identity."""
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "globalPlugins/claudeDesktopAccess"
PACKAGE = "_session_action_tests"
package = ModuleType(PACKAGE)
package.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = package
spec = importlib.util.spec_from_file_location(PACKAGE + ".sessionActions", ROOT / "sessionActions.py")
actions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(actions)


def attach(obj, children):
	obj.firstChild = children[0] if children else None
	for i, child in enumerate(children):
		child.parent = obj
		child.next = children[i + 1] if i + 1 < len(children) else None
	return obj


def node(role="grouping", classes="", props="", key="", children=(), name="anything"):
	obj = SimpleNamespace(role=role, name=name, states=(), parent=None, next=None, firstChild=None,
		UIAElement=SimpleNamespace(currentClassName=classes, currentAriaProperties=props,
			currentAriaRole=role, currentAcceleratorKey=key))
	return attach(obj, children)


class LiveSessionIdentityTests(unittest.TestCase):
	def test_ia2_current_values_override_stale_nvda_document_cache(self):
		root = node("document")
		root.name, root.value = "Previous - Claude Code", "https://claude.ai/epitaxy/local_previous"
		root.IAccessibleObject = SimpleNamespace(accValue=lambda child: "https://claude.ai/epitaxy/local_current",
			accName=lambda child: "Current - Claude Code")
		self.assertEqual(("/epitaxy/local_current", "Current"), actions.liveSessionDocument(root))

	def test_uia_current_legacy_value_overrides_stale_document_cache(self):
		root = node("document")
		root.value = "https://claude.ai/epitaxy/local_previous"
		properties = {1: "Aktuell - Claude Code", 2: object(), 3: "https://claude.ai/epitaxy/local_current"}
		root.UIAElement.GetCurrentPropertyValue = properties.__getitem__
		uia = SimpleNamespace(UIA_NamePropertyId=1, UIA_ValueValuePropertyId=2, UIA_LegacyIAccessibleValuePropertyId=3)
		with patch.dict(sys.modules, {"UIAHandler": uia}):
			self.assertEqual(("/epitaxy/local_current", "Aktuell"), actions.liveSessionDocument(root))

	def test_unavailable_uia_provider_never_falls_back_to_cached_session(self):
		root = node("document")
		root.value = "https://claude.ai/epitaxy/local_previous"
		def unavailable(propertyId):
			raise RuntimeError("provider disconnected")
		root.UIAElement.GetCurrentPropertyValue = unavailable
		uia = SimpleNamespace(UIA_NamePropertyId=1, UIA_ValueValuePropertyId=2, UIA_LegacyIAccessibleValuePropertyId=3)
		with patch.dict(sys.modules, {"UIAHandler": uia}):
			with self.assertRaises(RuntimeError):
				actions.liveSessionDocument(root)

	def test_foreign_native_document_value_is_rejected(self):
		root = node("document")
		root.IAccessibleObject = SimpleNamespace(accValue=lambda child: "https://example.org/epitaxy/local_current",
			accName=lambda child: "Current - Claude Code")
		self.assertEqual(("", ""), actions.liveSessionDocument(root))
