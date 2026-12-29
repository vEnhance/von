import os
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import BinaryIO

from ..rc import config


def _lock(file: BinaryIO, *, wait: bool = True) -> None:
    """Hold a lock until the file is closed, even if the process exits abruptly."""
    if os.name == "nt":
        import msvcrt

        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))


@contextmanager
def _updating(directory: Path) -> Generator[None, None, None]:
    # Serialize changes to the shared wrapper, never the editor sessions.
    with (directory / "lock").open("a+b") as guard:
        _lock(guard)
        yield


def _latest(directory: Path) -> tuple[int, str] | None:
    for marker in sorted(directory.glob("*.active"), reverse=True):
        with marker.open("r+b") as file:
            try:
                _lock(file, wait=False)
            except (BlockingIOError, PermissionError):
                # Windows locks byte zero. The path starts at byte one.
                file.seek(1)
                return int(marker.stem), os.fsdecode(file.read())
        # An editor process died without running its finally block.
        marker.unlink()
    return None


@contextmanager
def editing(full_path: str) -> Generator[None, None, None]:
    """Preview the most recently opened editor that is still running."""
    directory = Path(config().preview_path).parent / ".editors"
    directory.mkdir(parents=True, exist_ok=True)
    with ExitStack() as session:
        with _updating(directory):
            latest = _latest(directory)
            number = latest[0] + 1 if latest else 1
            marker = directory / f"{number:020d}.active"
            file = session.enter_context(marker.open("x+b"))
            file.write(b"\0" + os.fsencode(full_path))
            file.flush()
            _lock(file)
            make_preview(full_path)

        try:
            yield
        finally:
            with _updating(directory):
                session.close()
                marker.unlink()
                latest = _latest(directory)
                # Leave a newer editor alone. With none left, keep the last preview.
                if latest and latest[0] < number:
                    make_preview(latest[1])


def make_preview(full_path: str):
    preview_path = config().preview_path
    Path(preview_path).parent.mkdir(parents=True, exist_ok=True)
    if config().os == "windows":
        full_path = full_path.replace("\\", "/")  # lmao

    with open(preview_path, "w") as f:
        print(r"\documentclass[11pt]{scrartcl}", file=f)
        print(r"\usepackage[sexy]{evan}", file=f)
        print(r"\author{" + config().name + "}", file=f)

        print(r"\title{VON Preview}", file=f)
        print(r"\begin{document}", file=f)
        print(r"\input{" + full_path + "}", file=f)
        print(r"\end{document}", file=f)
