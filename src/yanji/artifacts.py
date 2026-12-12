"""Copy directories and check their files, paths, and permissions for changes."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import unicodedata
import uuid

from veritrail.canonical import sha256_json


class ArtifactError(ValueError):
    pass


def checked_path(path: Path, *, exists: bool = True) -> Path:
    """Reject links in the path, then resolve aliases to the same location."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    for part in reversed((absolute, *absolute.parents)):
        try:
            item = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(item.st_mode) or getattr(item, "st_file_attributes", 0) & 0x400:
            raise ArtifactError(f"Symlink/reparse paths are not accepted: {part}")
    if exists and not absolute.exists():
        raise ArtifactError(f"Path does not exist: {absolute}")
    # Check the supplied spelling before resolve can hide a symlink or reparse
    # point. Windows also gives a directory a short 8.3 alias; resolve then
    # unifies aliases/case, including existing parents of a future destination.
    return absolute.resolve(strict=exists)


def paths_overlap(first: Path, second: Path) -> bool:
    first, second = checked_path(first, exists=False), checked_path(second, exists=False)
    try:
        common = os.path.normcase(os.path.commonpath((str(first), str(second))))
    except ValueError:
        return False
    return common in (os.path.normcase(str(first)), os.path.normcase(str(second)))


def _name(name: str) -> None:
    if name.casefold() == ".git":
        raise ArtifactError("Candidate contains .git; select a clean delivery tree without Git metadata.")
    stem = name.split(".", 1)[0].upper()
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    if (name in ("", ".", "..") or any(char in name for char in '/\\:\x00')
            or name.endswith((".", " ")) or stem in reserved):
        raise ArtifactError(f"Non-portable or unsafe candidate path component: {name!r}")


def _file_hash(path: Path) -> tuple[str, int]:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ArtifactError(f"Only ordinary, non-hardlinked files are accepted: {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ArtifactError(f"Candidate file changed while opening: {path}")
        digest = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    current = path.lstat()
    keys = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, stat.S_IMODE(value.st_mode), value.st_nlink)
    if keys(before) != keys(after) or keys(before) != keys(current):
        raise ArtifactError(f"Candidate file changed during hashing: {path}")
    return digest.hexdigest(), stat.S_IMODE(before.st_mode)


def _scan(source: Path) -> tuple[dict, list[str], dict[str, int]]:
    root = checked_path(source)
    if not root.is_dir():
        raise ArtifactError(f"Candidate must be a directory: {root}")
    _name(root.name)
    files, modes, directories, names = {}, {}, [], set()

    def visit(directory: Path) -> None:
        for child in sorted(directory.iterdir(), key=lambda entry: entry.name):
            _name(child.name)
            checked_path(child)
            relative = child.relative_to(root).as_posix()
            collision_key = unicodedata.normalize("NFC", relative).casefold()
            if collision_key in names:
                raise ArtifactError(f"Case/normalization-colliding candidate path: {relative}")
            names.add(collision_key)
            item = child.lstat()
            if stat.S_ISDIR(item.st_mode):
                directories.append(relative)
                visit(child)
            elif stat.S_ISREG(item.st_mode):
                files[relative], modes[relative] = _file_hash(child)
            else:
                raise ArtifactError(f"Special files are not accepted: {child}")

    visit(root)
    files, modes, directories = dict(sorted(files.items())), dict(sorted(modes.items())), sorted(directories)
    identity = sha256_json({"schema_version": 1, "files": files, "directories": directories, "modes": modes})
    return {"sha256": identity, "files": files, "root": str(root)}, directories, modes


def tree_identity(source: Path) -> dict:
    """Hash files, relative paths, empty directories, and modes; omit the root path."""
    return _scan(source)[0]


def verify_snapshot(ref: dict) -> bool:
    if not isinstance(ref, dict) or not {"sha256", "files", "root"}.issubset(ref):
        raise ArtifactError("Malformed snapshot reference")
    actual = tree_identity(Path(ref["root"]))
    if actual["sha256"] != ref["sha256"] or actual["files"] != ref["files"]:
        raise ArtifactError("Snapshot bytes, directory shape, or file modes changed")
    return True


def snapshot_tree(source: Path, destination: Path) -> dict:
    source, destination = checked_path(source), checked_path(destination, exists=False)
    if paths_overlap(source, destination):
        raise ArtifactError("Candidate and snapshot destination must not contain one another")
    if destination.exists():
        raise FileExistsError(f"Snapshot destination already exists: {destination}")
    before, directories, modes = _scan(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    checked_path(destination.parent)
    staging = destination.parent / (".snapshot-incomplete-" + uuid.uuid4().hex)
    staging.mkdir()
    for directory in directories:
        (staging / directory).mkdir(parents=True, exist_ok=True)
    for relative in before["files"]:
        original, copied = source / relative, staging / relative
        copied.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(original, flags)
        try:
            with os.fdopen(fd, "rb", closefd=False) as input_stream, copied.open("xb") as output_stream:
                while chunk := input_stream.read(1024 * 1024):
                    output_stream.write(chunk)
                output_stream.flush()
                os.fsync(output_stream.fileno())
        finally:
            os.close(fd)
        os.chmod(copied, modes[relative])
    after, copied = tree_identity(source), tree_identity(staging)
    if before["sha256"] != after["sha256"] or before["sha256"] != copied["sha256"]:
        raise ArtifactError(f"Candidate changed while copying; incomplete snapshot retained at {staging}")
    if destination.exists():
        raise FileExistsError(f"Snapshot destination appeared during copy: {destination}")
    os.rename(staging, destination)
    result = {**before, "root": str(destination)}
    verify_snapshot(result)
    return result
