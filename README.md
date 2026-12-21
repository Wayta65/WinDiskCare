# WinDiskCare

WinDiskCare 是一款基于 Python / Tkinter 的 Windows 本地文件分析工具，用于识别重复文件、大文件、零字节文件和空目录，并提供可恢复的隔离区与 CSV 报告。

## 功能
- 按文件大小预筛选，再用分块 SHA-256 校验重复文件。
- 扫描目录并统计文件数、总大小、重复组和理论可释放空间。
- 扫描、隔离和恢复在后台线程执行，减少界面卡顿。
- 隔离清单原子写入；批量失败时回滚；恢复时防止覆盖已有文件。
- 拒绝处理符号链接，并验证隔离清单路径。
- 导出重复项、大文件、空文件、空目录和扫描错误 CSV。

## 环境
- Windows 10 / 11
- Python 3.10 或更高版本（安装时启用 Tcl/Tk）
- PyInstaller 6（仅打包时需要）

## 运行
```powershell
$env:PYTHONPATH = "src"
python src/run.py
```

## 测试
```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## 打包
```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\build_windows.ps1
```
产物位于 `dist/WinDiskCare/WinDiskCare.exe`，分发时请保留整个目录。

## 安全提示
首次使用请仅扫描自己创建的测试目录。隔离操作会移动文件，重要数据请先备份。默认隔离位置为 `%LOCALAPPDATA%\WinDiskCare\Quarantine`。本工具不会自动永久删除文件。
