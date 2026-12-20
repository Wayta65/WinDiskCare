from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime, timezone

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
            if len(group) > 1:
                try:
                    total += (len(group) - 1) * Path(group[0]).stat().st_size
                except OSError:
                    pass
        return total


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(CHUNK_SIZE), b''):
            digest.update(block)
    return digest.hexdigest()


def scan_directory(root: str | Path, large_threshold_mb: float = 100) -> ScanResult:
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        raise NotADirectoryError(str(base))
    result = ScanResult(str(base))
    by_size: dict[int, list[Path]] = {}
    threshold = max(0, int(large_threshold_mb * 1024 * 1024))
    for current, dirs, files in os.walk(base, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirs):
            candidate = current_path / dirname
            try:
                if not any(candidate.iterdir()):
                    result.empty_dirs.append(str(candidate))
            except OSError as exc:
                result.errors.append(f'{candidate}: {exc}')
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
                if size >= threshold and size > 0:
                    result.large_files.append(str(path))
                by_size.setdefault(size, []).append(path)
            except OSError as exc:
                result.errors.append(f'{path}: {exc}')
    for paths in by_size.values():
        if len(paths) < 2 or paths[0].stat().st_size == 0:
            continue
        hashes: dict[str, list[str]] = {}
        for path in paths:
            try:
                hashes.setdefault(sha256_file(path), []).append(str(path))
            except OSError as exc:
                result.errors.append(f'{path}: {exc}')
        result.duplicate_groups.extend(group for group in hashes.values() if len(group) > 1)
    return result


def _quarantine_root() -> Path:
    base = Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local' / 'share'))
    return base / 'WinDiskCare' / 'Quarantine'


def _manifest_path(root: Path) -> Path:
    return root / 'manifest.json'


def _load_manifest(root: Path) -> list[dict]:
    path = _manifest_path(root)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, list) or any(not isinstance(x, dict) for x in data):
        raise ValueError('隔离清单格式错误，已停止操作以保护数据')
    return data


def quarantine_files(paths: list[str | Path], quarantine_root: str | Path | None = None) -> list[str]:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    root.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(root)
    moved: list[str] = []
    for raw in paths:
        source = Path(raw).expanduser().resolve()
        if not source.is_file() or source.is_symlink():
            raise FileNotFoundError(str(source))
        token = uuid.uuid4().hex
        target = root / token
        shutil.move(str(source), str(target))
        manifest.append({'id': token, 'original_path': str(source), 'quarantine_path': str(target), 'time': datetime.now(timezone.utc).isoformat()})
        moved.append(token)
        _manifest_path(root).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return moved


def list_quarantined(quarantine_root: str | Path | None = None) -> list[dict]:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    return _load_manifest(root)


def restore_file(item_id: str, quarantine_root: str | Path | None = None) -> str:
    root = Path(quarantine_root) if quarantine_root else _quarantine_root()
    manifest = _load_manifest(root)
    matches = [x for x in manifest if x.get('id') == item_id]
    if len(matches) != 1:
        raise KeyError(item_id)
    item = matches[0]
    source, target = Path(item['quarantine_path']), Path(item['original_path'])
    if not source.is_file():
        raise FileNotFoundError(str(source))
    if target.exists():
        raise FileExistsError(f'恢复目标已存在，拒绝覆盖：{target}')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))
    manifest.remove(item)
    _manifest_path(root).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return str(target)


def export_csv(result: ScanResult, destination: str | Path) -> str:
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for group in result.duplicate_groups:
        for path in group:
            rows.append(('duplicate', path, ''))
    rows += [('large_file', p, '') for p in result.large_files]
    rows += [('empty_file', p, '') for p in result.empty_files]
    rows += [('empty_directory', p, '') for p in result.empty_dirs]
    with dest.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.writer(stream)
        writer.writerow(['category', 'path', 'note'])
        writer.writerows(rows)
    return str(dest)
