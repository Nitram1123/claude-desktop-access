"""Audit the Claude beta without claiming live NVDA verification."""
import argparse
import ast
import hashlib
import io
from pathlib import Path, PurePosixPath
import re
import tempfile
import wave
import zipfile

from build_addon import buildPackage, packageData, packageFiles


def checkGlobalScope(source, path):
	"""Reject assignable global commands, including aliases without a default binding."""
	for node in ast.walk(ast.parse(source, filename=str(path))):
		if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			name = node.name
			for decorator in node.decorator_list:
				func = decorator.func if isinstance(decorator, ast.Call) else decorator
				if getattr(func, "id", getattr(func, "attr", "")) == "script":
					raise ValueError(f"Global script decorator at {path}:{node.lineno}")
		elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store):
			name = getattr(node, "id", getattr(node, "attr", ""))
		elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("bindGesture", "bindGestures"):
			raise ValueError(f"Global gesture binding at {path}:{node.lineno}")
		elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "setattr" and len(node.args) >= 2:
			key = node.args[1]
			name = key.value if isinstance(key, ast.Constant) and isinstance(key.value, str) else ""
		else:
			continue
		if name.startswith("script_") or name in ("__gestures", "_GlobalPlugin__gestures"):
			raise ValueError(f"Global command or gesture {name} at {path}:{node.lineno}")


def manifestVersionMatches(manifest, version):
	return bool(re.search(rf"(?m)^version = {re.escape(version)}$", manifest))


def audit(projectRoot, packagePath, version):
	projectRoot = Path(projectRoot)
	manifest = (projectRoot / "manifest.ini").read_text(encoding="utf-8")
	for field in ("name = claudeDesktopAccess", f"version = {version}", "minimumNVDAVersion = 2026.2.0", "lastTestedNVDAVersion = 2026.2.0", "url = https://github.com/jcoffin1/claude-desktop-access", "docFileName = readme.md"):
		assert field in manifest.splitlines(), f"Incorrect manifest field: {field}"
	assert "(Beta)" in manifest, "Beta label missing"
	plugin = (projectRoot / "globalPlugins/claudeDesktopAccess/__init__.py").read_text(encoding="utf-8")
	assert f'ADDON_VERSION = "{version}"' in plugin
	assert 'CONFIG_SECTION = "claudeDesktopAccess"' in plugin
	assert 'DEFAULT_SUPPORTED_APP_NAMES = "claude"' in plugin
	assert f'[string]$Version = "{version}"' in (projectRoot / "build.ps1").read_text(encoding="utf-8")
	assert f"## {version}" in (projectRoot / "changelog.md").read_text(encoding="utf-8")
	app = (projectRoot / "appModules/claude.py").read_text(encoding="utf-8")
	assert 'class AppModule(appModuleHandler.AppModule)' in app
	assert len(re.findall(r'"kb:control\+[0-9]":', app)) == 10
	assert '"kb:NVDA+`": "toggleConversationMode"' in app
	paths = tuple(packageFiles(projectRoot))
	expected = tuple(path.relative_to(projectRoot).as_posix() for path in paths)
	assert [name for name in expected if name.startswith("appModules/")] == ["appModules/claude.py"]
	pythonCount = 0
	for path in paths:
		if path.suffix != ".py":
			continue
		pythonCount += 1
		source = path.read_text(encoding="utf-8")
		compile(source, str(path), "exec")
		if path.relative_to(projectRoot).parts[0] == "globalPlugins":
			checkGlobalScope(source, path)
		for forbidden in ("CODEX_HOME", "CODE_HOME", "codex://", "code://", "session_index.jsonl", "chatgpt.com", "globalPlugins.codexStatusAnnouncer"):
			assert forbidden not in source, f"Upstream product dependency: {path.name}: {forbidden}"
	with zipfile.ZipFile(packagePath) as archive:
		names = tuple(archive.namelist())
		assert names == expected, "Unexpected archive contents or ordering"
		assert len(names) == len(set(names)), "Duplicate archive member"
		assert archive.testzip() is None, "Corrupt archive"
		assert sum(name.endswith(".wav") for name in names) == 51
		for path, name in zip(paths, names):
			assert not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts
			assert "__pycache__" not in name and not name.endswith((".pyc", ".pyo"))
			data = archive.read(name)
			assert data == packageData(path), f"Source/package mismatch: {name}"
			if name.endswith(".wav"):
				with wave.open(io.BytesIO(data)) as sound:
					assert sound.getnframes() > 0 and sound.getnchannels() in (1, 2)
	with tempfile.TemporaryDirectory() as directory:
		copy = Path(directory) / "reproduction.nvda-addon"
		buildPackage(projectRoot, copy)
		assert hashlib.sha256(copy.read_bytes()).digest() == hashlib.sha256(Path(packagePath).read_bytes()).digest(), "Build is not reproducible"
	return pythonCount, len(expected)


if __name__ == "__main__":
	parser = argparse.ArgumentParser()
	parser.add_argument("package")
	parser.add_argument("version")
	args = parser.parse_args()
	count, entries = audit(Path(__file__).resolve().parents[1], args.package, args.version)
	print(f"Claude beta audit passed: {count} Python files, {entries} archive entries; reproducible package. Live testing outstanding.")
