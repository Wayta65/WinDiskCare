# WinDiskCare

WinDiskCare 是一款基于 Python/Tkinter 的 Windows 本地冗余文件检测与磁盘空间分析工具。它只扫描用户主动选择的目录，不会自动永久删除文件。

## 功能
- 按文件大小预筛选，再使用分块 SHA-256 精确识别重复文件。
- 统计大文件、零字节文件、空文件夹和理论可释放空间。
- 后台线程执行扫描，避免扫描期间主界面长时间无响应。
- 将用户选中的文件移动到隔离区，并通过清单记录原路径；支持恢复，恢复时拒绝覆盖已有文件。
- 将扫描结果导出为 CSV。

## 环境与启动
建议 Windows 10/11、Python 3.10+，安装 Python 时启用 Tcl/Tk。

```powershell
$env:PYTHONPATH = "src"
python src/run.py
```

## 测试
```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## Windows EXE 打包
```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\build_windows.ps1
```
打包产物位于 `dist/WinDiskCare/`，分发时请保留整个目录。

## 安全说明
首次演示建议使用专门创建的测试文件夹。不要将 Windows、Program Files 等系统目录作为首次扫描对象。隔离操作会移动文件，操作前请确认选择；重要资料请先备份。
