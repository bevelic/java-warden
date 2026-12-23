"""Use the standalone bootstrap's allowlist also for CLI, install and dispatch."""

import ast
from pathlib import Path


def frozen():
    return (
        "RUNTIME = "
        + repr(RUNTIME)
        + "\n\ndef frozen():\n    from pathlib import Path\n    return Path(__file__).read_bytes()\n"
    ).encode()


def _read():
    config = ast.parse(
        (Path(__file__).resolve().parents[1] / "bootstrap.py").read_bytes()
    )
    files = next(
        ast.literal_eval(n.value)
        for n in config.body
        if isinstance(n, ast.Assign) and n.targets[0].id == "FILES"
    )
    if len(set(files)) != len(files) or any(
        Path(f).name != f or f == "edition.py" for f in files
    ):
        raise ValueError("运行时清单无效")
    return (*files, "edition.py")


RUNTIME = _read()
