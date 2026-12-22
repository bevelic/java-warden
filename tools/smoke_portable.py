"""Offline release check for the actual executable on Windows, macOS and Linux."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def smoke(folder):
    home = folder / "home"
    project = home / "Demo 中文"
    child = project / "module"
    child.mkdir(parents=True)
    state = folder / "state"
    dest = home / ".local/bin" / ("warden.cmd" if os.name == "nt" else "warden")
    env = dict(
        os.environ,
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_STATE_HOME=str(state),
        PATH=str(dest.parent) + os.pathsep + os.environ["PATH"],
    )
    pyz = folder / "java-warden.pyz"
    subprocess.run(
        [sys.executable, str(ROOT / "tools/package.py"), str(pyz)], check=True, env=env
    )

    def run(*args, cwd=child, package=False):
        command = (
            [sys.executable, "-I", "-X", "utf8", str(pyz)] if package else [str(dest)]
        )
        result = subprocess.run(
            [*command, *args, "--json"],
            cwd=cwd,
            env=env,
            check=True,
            capture_output=True,
            timeout=25,
        )
        return json.loads(result.stdout)

    assert run("install", "--cli-only", cwd=home, package=True)["status"] == "cli-only"
    assert dest.is_file() and not (home / "AGENTS.md").exists()
    assert run("rules", "BigDecimal")["handbook"]
    (project / "pom.xml").write_text("<project/>", encoding="utf-8")
    clients = (
        "codex,claude,zcode,kimi,opencode,gemini,antigravity,cursor,copilot,kiro,"
        "qwen,qoder,trae,trae-cli,droid,devin,kilo,codebuddy"
    )
    flags = ["install", "--agents", clients, "--hooks"]
    data = run(*flags)
    assert data["hooks"] == (os.name != "nt") and len(data["agents"]) == 18
    assert len(data["hook_clients"]) == (0 if os.name == "nt" else 17)
    assert run("doctor")["status"] == "installed"
    assert not run(*flags)["changed"]
    assert run("uninstall")["status"] == "uninstalled"
    assert not (project / "AGENTS.md").exists()
    assert (
        run("install", "--global", "--agents", "chatgpt,claude-desktop,opencode.app")[
            "scope"
        ]
        == "global"
    )
    assert run("doctor")["status"] == "installed"
    assert not (project / "AGENTS.md").exists() and not (home / "AGENTS.md").exists()
    assert run("uninstall", "--global")["status"] == "uninstalled"
    assert (
        run("uninstall", "--cli-only", cwd=home, package=True)["status"] == "cli-only"
    )
    assert not dest.exists()
    print("PASS", sys.platform, sys.version.split()[0])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp).resolve())
