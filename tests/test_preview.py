import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

import pytest

from von.controller import add, edit, preview
from von.rc import Config


def test_close_middle_editor_first(von_config: Config):
    path = Path(von_config.preview_path)
    with preview.editing("A.tex"), ExitStack() as middle:
        middle.enter_context(preview.editing("B.tex"))
        with preview.editing("C.tex"):
            middle.close()
            assert r"\input{C.tex}" in path.read_text()
        assert r"\input{A.tex}" in path.read_text()
    # As with a single editor, the last preview stays available.
    assert r"\input{A.tex}" in path.read_text()


def test_independent_sessions_for_same_file(von_config: Config):
    path = Path(von_config.preview_path)
    with preview.editing("A.tex"), preview.editing("B.tex"):
        with preview.editing("A.tex"):
            assert r"\input{A.tex}" in path.read_text()
        assert r"\input{B.tex}" in path.read_text()


def test_discard_abandoned_editor(von_config: Config):
    path = Path(von_config.preview_path)
    with preview.editing("A.tex"):
        subprocess.run(
            [
                sys.executable,
                "-c",
                """
import os
from von.controller import preview
from von.rc import load_config, set_config
set_config(load_config())
with preview.editing("B.tex"):
    os._exit(0)  # skip context manager cleanup
""",
            ],
            check=True,
        )
        assert r"\input{B.tex}" in path.read_text()
        with preview.editing("C.tex"):
            assert r"\input{C.tex}" in path.read_text()
        assert r"\input{A.tex}" in path.read_text()


def test_restore_after_editor_error(
    db: Path, von_config: Config, monkeypatch, tmp_path
):
    monkeypatch.setattr(add.tempfile, "tempdir", str(tmp_path))
    path = Path(von_config.preview_path)

    def fail(args):
        assert r"\input{previous.tex}" not in path.read_text()
        raise OSError("editor unavailable")

    with preview.editing("previous.tex"):
        monkeypatch.setattr(edit.subprocess, "call", fail)
        with pytest.raises(OSError, match="editor unavailable"):
            edit.main(["USAMO 2000/6"])
        assert r"\input{previous.tex}" in path.read_text()

        monkeypatch.setattr(add.subprocess, "run", fail)
        with pytest.raises(OSError, match="editor unavailable"):
            add.user_file_input(extension="von.tex", show_preview=True)
        assert r"\input{previous.tex}" in path.read_text()
