# WinDiskCare

WinDiskCare 是一款基于 Python / Tkinter 的 Windows 本地文件分析工具，用于识别重复文件、大文件、零字节文件和空目录，并支持批量选择、定位和删除文件。

## 功能
- 按文件大小预筛选，再用分块 SHA-256 校验重复文件。
- 扫描目录并统计文件数、总大小、重复组和理论可释放空间。
- 结果列表支持 Ctrl/Shift 多选、全选和取消选择。
- 可定位单个选中结果；双击结果也可在文件资源管理器中定位。
- 支持一次选择多个文件并批量移入系统回收站。
- 批量删除前先验证所有目标；跳过空目录和符号链接，删除前显示确认提示。
- 扫描工作在后台线程执行，减少界面卡顿。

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

## 删除说明
批量删除会将文件移动到 Windows 回收站，而不是直接永久擦除。请在确认列表和文件路径后再操作；重要文件建议先备份。空文件夹不会随批量删除按钮删除。
