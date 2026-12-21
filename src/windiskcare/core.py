from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import tempfile
import uuid

from send2trash import send2trash
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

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


def _quarantine_root() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return base / "WinDiskCare" / "Quarantine"


def _manifest_path(root: Path) -> Path:
    return root / "manifest.json"


def _load_manifest(root: Path) -> list[dict]:
    path = _manifest_path(root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("隔离清单无法读取或 JSON 已损坏，已停止操作以保护数据") from exc
    if not isinstance(data, list):
        raise ValueError("隔离清单格式错误：顶层必须为列表")
    seen: set[str] = set()
    required = {"id", "original_path", "quarantine_path", "time"}
    for item in data:
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError("隔离清单条目缺少必要字段")
        if not all(isinstance(item[key], str) and item[key] for key in required):
            raise ValueError("隔离清单字段类型或内容无效")
        if item["id"] in seen:
            raise ValueError("隔离清单存在重复 ID")
        seen.add(item["id"])
    return data


def _save_manifest(root: Path, manifest: list[dict]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="manifest-", suffix=".tmp", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, _manifest_path(root))
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def quarantine_files(paths: list[str | Path], quarantine_root: str | Path | None = None) -> list[str]:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    root.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(root)
    moved: list[tuple[Path, Path, dict]] = []
    seen_sources: set[Path] = set()
    try:
        for raw in paths:
            original = Path(raw).expanduser()
            if original.is_symlink():
                raise ValueError(f"不允许隔离符号链接：{original}")
            source = original.resolve(strict=True)
            if not source.is_file() or source in seen_sources:
                raise FileNotFoundError(str(source))
            seen_sources.add(source)
            token = uuid.uuid4().hex
            target = root / token
            if target.exists():
                raise FileExistsError(str(target))
            shutil.move(str(source), str(target))
            item = {
                "id": token,
                "original_path": str(source),
                "quarantine_path": str(target),
                "time": datetime.now(timezone.utc).isoformat(),
            }
            moved.append((source, target, item))
            manifest.append(item)
        _save_manifest(root, manifest)
    except Exception:
        for source, target, _item in reversed(moved):
            try:
                if target.exists() and not source.exists():
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(target), str(source))
            except OSError:
                pass
        raise
    return [item["id"] for _source, _target, item in moved]


def list_quarantined(quarantine_root: str | Path | None = None) -> list[dict]:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    return _load_manifest(root)


def restore_file(item_id: str, quarantine_root: str | Path | None = None) -> str:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    manifest = _load_manifest(root)
    matches = [item for item in manifest if item["id"] == item_id]
    if len(matches) != 1:
        raise KeyError(item_id)
    item = matches[0]
    source = Path(item["quarantine_path"])
    target = Path(item["original_path"])
    if source.parent.resolve() != root.resolve():
        raise ValueError("隔离文件路径不在隔离区内，拒绝恢复")
    if not source.is_file() or source.is_symlink():
        raise FileNotFoundError(str(source))
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"恢复目标已存在，拒绝覆盖：{target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))
    updated = [entry for entry in manifest if entry["id"] != item_id]
    try:
        _save_manifest(root, updated)
    except Exception:
        try:
            if target.exists() and not source.exists():
                shutil.move(str(target), str(source))
        except OSError:
            pass
        raise
    return str(target)



def delete_files(paths: list[str | Path]) -> list[str]:
    """Move selected files to the operating system recycle bin, never permanently unlink them."""
    deleted: list[str] = []
    seen: set[Path] = set()
    for raw in paths:
        original = Path(raw).expanduser()
        if original.is_symlink():
            raise ValueError(f"不允许删除符号链接：{original}")
        target = original.resolve(strict=True)
        if not target.is_file():
            raise FileNotFoundError(str(target))
        if target in seen:
            continue
        seen.add(target)
        send2trash(str(target))
        deleted.append(str(target))
    return deleted


def export_csv(result: ScanResult, destination: str | Path) -> str:
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[str, str, str]] = []
    for group in result.duplicate_groups:
        for path in group:
            rows.append(("duplicate", path, f"group_size={len(group)}"))
    rows.extend(("large_file", path, "") for path in result.large_files)
    rows.extend(("empty_file", path, "") for path in result.empty_files)
    rows.extend(("empty_directory", path, "") for path in result.empty_dirs)
    rows.extend(("error", "", error) for error in result.errors)
    with dest.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["category", "path", "note"])
        writer.writerows(rows)
    return str(dest)
