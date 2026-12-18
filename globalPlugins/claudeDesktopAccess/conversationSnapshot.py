"""Guard NVDA virtual-buffer reads and share one snapshot per update."""

import time

import textInfos


class BufferUnavailable(Exception):
	"""The interceptor is loading, has been replaced, or lost its RPC context."""


def bufferReady(buffer):
	"""A Chromium interceptor can exist long before it has a valid RPC handle."""
	try:
		return bool(
			buffer is not None
			and not getattr(buffer, "isLoading", False)
			and getattr(buffer, "isReady", True)
			and getattr(buffer, "VBufHandle", True)
		)
	except Exception:
		return False


def prepareBuffer(buffer):
	"""Retry NVDA's deferred preparation only once its helper is connected.

	When NVDA starts with a document focused, VirtualBuffer.prepare can return
	early without scheduling a load. Use the normal interceptor lifecycle when
	the binding arrives. Never force browse mode or synthesize a focus change.
	"""
	if bufferReady(buffer) or getattr(buffer, "isLoading", False) or not getattr(buffer, "shouldPrepare", False):
		return
	root = buffer.rootNVDAObject
	if (
		getattr(getattr(root, "appModule", None), "helperLocalBindingHandle", None)
		and getattr(root, "treeInterceptor", None) is buffer
		and getattr(buffer, "isAlive", True)
	):
		buffer.prepare()


def invalidateSnapshot(owner):
	owner._conversationSnapshot = None
	owner._snapshotRevision = getattr(owner, "_snapshotRevision", 0) + 1


def snapshotFields(owner, buffer):
	"""Only observed buffers can share content across reads.

	Keep a single generation. A one-second expiry also covers backends which
	occasionally skip notifications. Check for replacement during the RPC call.
	"""
	if not bufferReady(buffer):
		invalidateSnapshot(owner)
		raise BufferUnavailable
	observer = getattr(owner, "_nativeTaskObserver", None)
	observed = observer is not None and observer.observes(buffer)
	cached = getattr(owner, "_conversationSnapshot", None)
	if observed and cached is not None:
		previous, timestamp, fields = cached
		if previous is buffer and time.monotonic() - timestamp < 1:
			return fields
	revision = getattr(owner, "_snapshotRevision", 0)
	try:
		# Chromium's isAlive may call COM. Check once before an actual read,
		# never repeatedly while waiting for the RPC binding to become ready.
		if not getattr(buffer, "isAlive", True):
			invalidateSnapshot(owner)
			raise BufferUnavailable
		fields = tuple(buffer.makeTextInfo(textInfos.POSITION_ALL).getTextWithFields())
	except OSError as error:
		invalidateSnapshot(owner)
		if getattr(error, "winerror", None) == 1775:
			raise BufferUnavailable from error
		raise
	if not bufferReady(buffer) or revision != getattr(owner, "_snapshotRevision", 0):
		raise BufferUnavailable
	if observed and fields:
		owner._conversationSnapshot = buffer, time.monotonic(), fields
	return fields
