"""Synthetic NVDA startup, update, and real message-command lifecycle tests."""

import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[1] / "globalPlugins/claudeDesktopAccess"


def load(name):
	spec = importlib.util.spec_from_file_location(name, PLUGIN / (name + ".py"))
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


with patch.dict(sys.modules, textInfos=Obj(POSITION_ALL="all"), wx=Obj(), logHandler=Obj(log=Obj())):
	snapshots = load("conversationSnapshot")

class SnapshotTests(unittest.TestCase):
	def setUp(self):
		self.owner = Obj()
		self.reads = []
		self.fields = ["initial"]
		def info(position):
			self.reads.append(position)
			return Obj(getTextWithFields=lambda: self.fields)
		self.buffer = Obj(makeTextInfo=info, isReady=True, _handleUpdate=lambda: None)

	def test_loading_absent_invalid_and_dead_buffers_never_read_an_rpc_handle(self):
		for attrs in (dict(isLoading=True), dict(isReady=False), dict(VBufHandle=None),
			dict(VBufHandle=0), dict(isAlive=False)):
			with self.assertRaises(snapshots.BufferUnavailable):
				snapshots.snapshotFields(self.owner, Obj(makeTextInfo=self.buffer.makeTextInfo, **attrs))
		with self.assertRaises(snapshots.BufferUnavailable):
			snapshots.snapshotFields(self.owner, None)
		self.assertFalse(self.reads)

	def test_only_null_context_error_is_recovered_as_loading(self):
		def disconnected(where):
			error = OSError("the RPC context has been released")
			error.winerror = code
			raise error
		self.buffer.makeTextInfo = disconnected
		for code, expected in ((1775, snapshots.BufferUnavailable), (5, OSError)):
			with self.assertRaises(expected):
				snapshots.snapshotFields(self.owner, self.buffer)

	def test_interceptor_preparation_is_retried_only_when_the_helper_connects(self):
		calls = []
		root = Obj(appModule=Obj(helperLocalBindingHandle=None))
		def prepare():
			calls.append("prepare")
			self.buffer.isLoading = True
		self.buffer.shouldPrepare, self.buffer.prepare = True, prepare
		root.treeInterceptor = self.buffer
		self.buffer.rootNVDAObject, self.buffer.isReady = root, False
		snapshots.prepareBuffer(self.buffer)
		root.appModule.helperLocalBindingHandle = 1
		root.treeInterceptor = Obj()
		snapshots.prepareBuffer(self.buffer)
		self.assertFalse(calls)
		root.treeInterceptor = self.buffer
		snapshots.prepareBuffer(self.buffer)
		snapshots.prepareBuffer(self.buffer)
		self.assertEqual(["prepare"], calls)
		self.assertFalse(self.reads)

	def test_reentrant_update_during_field_read_cannot_cache_inconsistent_values(self):
		def stale():
			snapshots.invalidateSnapshot(self.owner)
			return ["wrong session"]
		self.buffer.makeTextInfo = lambda position: Obj(getTextWithFields=stale)
		with self.assertRaises(snapshots.BufferUnavailable):
			snapshots.snapshotFields(self.owner, self.buffer)
		self.assertIsNone(self.owner._conversationSnapshot)
