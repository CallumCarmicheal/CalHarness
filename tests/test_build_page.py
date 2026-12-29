"""Building the page at the start: which tool, and what happens when it does not work. No tool is really run."""

from __future__ import annotations

import json
import subprocess

import pytest

from scripts import build_page


@pytest.fixture
def web(tmp_path, monkeypatch):
    """A page of its own, and what would have been run in it."""
    monkeypatch.setattr(build_page, "WEB", tmp_path)
    monkeypatch.setattr(build_page, "PAGE", tmp_path / "dist" / "index.html")
    monkeypatch.setattr(build_page, "MODULES", tmp_path / "node_modules")
    monkeypatch.setattr(build_page, "MADE", tmp_path / "node_modules" / ".calharness.json")
    monkeypatch.setattr(build_page.sys, "argv", ["build_page.py"])
    monkeypatch.delenv("CALHARNESS_PAGE_TOOL", raising=False)
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "pnpm-lock.yaml").write_text("")
    ran = []

    def run(command, **more):
        ran.append(command)
        (tmp_path / "node_modules").mkdir(exist_ok=True)
        return subprocess.CompletedProcess(
            command, int(command[1:] == ["run", "build"] and tmp_path.name in there), "1.2"
        )

    there: dict = {}
    monkeypatch.setattr(build_page.subprocess, "run", run)
    monkeypatch.setattr(build_page, "find", lambda name: name if name in there.get("tools", ()) else None)
    return tmp_path, ran, there


def test_pnpm_comes_first_and_then_npm(web):
    folder, ran, there = web
    there["tools"] = ["npm", "yarn", "pnpm"]
    assert build_page.main() == 0
    assert ran == [["pnpm", "install", "--frozen-lockfile"], ["pnpm", "run", "build"]]
    ran.clear()
    assert build_page.main() == 0 and ran == [["pnpm", "run", "build"]]  # Nothing new to install.
    (folder / "pnpm-lock.yaml").write_text("other")
    there["tools"] = ["yarn", "npm"]
    (folder / "node_modules" / "old").touch()
    ran.clear()
    assert build_page.main() == 0 and [c[:2] for c in ran] == [["npm", "install"], ["npm", "run"]]
    assert "--ignore-scripts" in ran[0] and not (folder / "node_modules" / "old").exists()
    assert json.loads(build_page.MADE.read_text())["tool"] == "npm"


def test_any_other_tool_can_be_named(web, monkeypatch):
    _, ran, there = web
    there["tools"] = ["pnpm", "vlt"]
    monkeypatch.setenv("CALHARNESS_PAGE_TOOL", "vlt")
    assert build_page.main() == 0 and ran == [["vlt", "install"], ["vlt", "run", "build"]]


def test_the_page_from_before_is_used(web, monkeypatch, capsys):
    folder, _, there = web
    assert build_page.main() == 1 and "https://pnpm.io" in capsys.readouterr().out  # No tool, and no page.
    build_page.PAGE.parent.mkdir()
    build_page.PAGE.touch()
    assert build_page.main() == 0 and "the page from before" in capsys.readouterr().out
    there["tools"] = ["pnpm"]
    there[folder.name] = "The build fails."
    assert build_page.main() == 0 and "pnpm run build did not work" in capsys.readouterr().out
    monkeypatch.setattr(build_page.sys, "argv", ["build_page.py", "--strict"])
    assert build_page.main() == 1
