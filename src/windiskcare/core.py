from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

from send2trash import send2trash

CHUNK_SIZE = 1024 * 1024


@dataclass
class ScanResult:
    root: str
    files_scanned: int = 0
    total_bytes: int = 0
    duplicate_groups: list[list[str]] = field(default_factory=list)
    large_files: list[str] = field(default_factory=list)
    empty_files: list[str] = field(default_factory=list)
    empty_dirs: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def reclaimable_bytes(self) -> int:
        total = 0
        for group in self.duplicate_groups:
            if len(group) < 2:
                continue
            try:
                sizes = [Path(item).stat().st_size for item in group]
                if len(set(sizes)) == 1:
                    total += sizes[0] * (len(group) - 1)
            except OSError:
                continue
        return total


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def scan_directory(root: str | Path, large_threshold_mb: float = 100) -> ScanResult:
    try:
        threshold_value = float(large_threshold_mb)
    except (TypeError, ValueError) as exc:
        raise ValueError("大文件阈值必须是非负数字") from exc
    if threshold_value < 0:
        raise ValueError("大文件阈值不能为负数")
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        raise NotADirectoryError(str(base))

    result = ScanResult(str(base))
    by_size: dict[int, list[Path]] = {}
    threshold = int(threshold_value * 1024 * 1024)
    for current, dirs, files in os.walk(base, followlinks=False):
        current_path = Path(current)
        dirs[:] = [name for name in dirs if not (current_path / name).is_symlink()]
        for dirname in list(dirs):
            candidate = current_path / dirname
            try:
                if not any(candidate.iterdir()):
                    result.empty_dirs.append(str(candidate))
            except OSError as exc:
                result.errors.append(f"{candidate}: {exc}")
        for filename in files:
            path = current_path / filename
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                size = path.stat().st_size
                result.files_scanned += 1
                result.total_bytes += size
                if size == 0:
                    result.empty_files.append(str(path))
                elif size >= threshold:
                    result.large_files.append(str(path))
                by_size.setdefault(size, []).append(path)
            except OSError as exc:
                result.errors.append(f"{path}: {exc}")

    for paths in by_size.values():
        if len(paths) < 2 or paths[0].stat().st_size == 0:
            continue
        hashes: dict[str, list[str]] = {}
        for path in paths:
            try:
                hashes.setdefault(sha256_file(path), []).append(str(path))
            except OSError as exc:
                result.errors.append(f"{path}: {exc}")
        result.duplicate_groups.extend(group for group in hashes.values() if len(group) > 1)
    return result


def delete_files(paths: list[str | Path]) -> list[str]:
    """Move selected regular files to the OS recycle bin after validating the whole batch."""
    validated: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        original = Path(raw).expanduser()
        if original.is_symlink():
            raise ValueError(f"不允许删除符号链接：{original}")
        target = original.resolve(strict=True)
        if not target.is_file():
            raise ValueError(f"只允许删除文件，不能删除目录：{target}")
        if target not in seen:
            seen.add(target)
            validated.append(target)

    deleted: list[str] = []
    for target in validated:
        send2trash(str(target))
        deleted.append(str(target))
    return deleted
