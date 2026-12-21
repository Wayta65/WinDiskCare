from __future__ import annotations

import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from .core import delete_files, scan_directory
from .selection import SelectionModel


class WinDiskCareApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("WinDiskCare - 本地磁盘空间管理")
        self.root.geometry("1080x700")
        self.result = None
        self._busy = False
        self._selection = SelectionModel()
        self._build()

    def _build(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="扫描目录").pack(side="left")
        self.path_var = tk.StringVar(value=str(Path.home()))
        ttk.Entry(top, textvariable=self.path_var, width=65).pack(side="left", padx=6, fill="x", expand=True)
        ttk.Button(top, text="浏览", command=self._browse).pack(side="left")
        ttk.Label(top, text="大文件阈值(MB)").pack(side="left", padx=(12, 3))
        self.threshold = tk.StringVar(value="100")
        ttk.Entry(top, textvariable=self.threshold, width=8).pack(side="left")
        self.scan_button = ttk.Button(top, text="开始扫描", command=self._scan)
        self.scan_button.pack(side="left", padx=6)

        self.status = tk.StringVar(value="请选择目录并开始扫描")
        ttk.Label(self.root, textvariable=self.status, padding=(10, 2)).pack(fill="x")
        self.summary = tk.StringVar(value="尚无扫描结果")
        ttk.Label(self.root, textvariable=self.summary, padding=10).pack(fill="x")

        columns = ("checked", "category", "path")
        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=10, pady=5)
        # Use explicit checkbox state instead of native extended row selection.
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("checked", text="勾选")
        self.tree.heading("category", text="类别")
        self.tree.heading("path", text="路径")
        self.tree.column("checked", width=64, minwidth=64, stretch=False, anchor="center")
        self.tree.column("category", width=130, stretch=False)
        self.tree.column("path", width=850)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<space>", self._toggle_focused_shortcut)
        self.tree.bind("<Control-a>", self._select_all_shortcut)
        self.tree.bind("<Control-A>", self._select_all_shortcut)

        bottom = ttk.Frame(self.root, padding=10)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="全选", command=self._select_all).pack(side="left")
        ttk.Button(bottom, text="取消全选", command=self._clear_selection).pack(side="left", padx=4)
        ttk.Button(bottom, text="定位文件", command=self._locate_selected).pack(side="left", padx=4)
        self.delete_button = ttk.Button(bottom, text="删除勾选文件", command=self._delete_selected)
        self.delete_button.pack(side="left", padx=4)
        self.selection_status = tk.StringVar(value="已勾选 0 项")
        ttk.Label(bottom, textvariable=self.selection_status).pack(side="right")

    def _set_busy(self, busy: bool, message: str = ""):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.scan_button.configure(state=state)
        self.delete_button.configure(state=state)
        if message:
            self.status.set(message)

    def _run_background(self, work: Callable, on_success: Callable, action: str):
        if self._busy:
            return
        self._set_busy(True, f"{action}处理中，请稍候…")

        def worker():
            try:
                value, error = work(), None
            except Exception as exc:
                value, error = None, exc
            self.root.after(0, lambda: self._finish_background(value, error, on_success, action))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_background(self, value, error, on_success: Callable, action: str):
        self._set_busy(False)
        if error is not None:
            self.status.set(f"{action}失败")
            messagebox.showerror(f"{action}失败", str(error), parent=self.root)
            return
        on_success(value)

    def _browse(self):
        chosen = filedialog.askdirectory(parent=self.root)
        if chosen:
            self.path_var.set(chosen)

    def _scan(self):
        try:
            threshold = float(self.threshold.get())
            if threshold < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("输入错误", "大文件阈值必须是非负数字", parent=self.root)
            return

        def done(result):
            self.result = result
            self._selection.clear()
            self.tree.delete(*self.tree.get_children())
            categories = [
                ("重复文件", [path for group in result.duplicate_groups for path in group]),
                ("大文件", result.large_files),
                ("空文件", result.empty_files),
                ("空文件夹", result.empty_dirs),
            ]
            for category, paths in categories:
                for path in paths:
                    self.tree.insert("", "end", values=("[ ]", category, path))
            self.summary.set(
                f"扫描文件 {result.files_scanned} 个 | 重复组 {len(result.duplicate_groups)} 组 | "
                f"预计可释放 {result.reclaimable_bytes / 1024 / 1024:.2f} MB | "
                f"空文件 {len(result.empty_files)} 个 | 空目录 {len(result.empty_dirs)} 个"
            )
            self.status.set(f"扫描完成；访问错误 {len(result.errors)} 项")
            self._selection_changed()

        self._run_background(lambda: scan_directory(self.path_var.get(), threshold), done, "扫描")

    def _set_checked(self, item: str, checked: bool):
        values = list(self.tree.item(item, "values"))
        if not values:
            return
        if checked:
            self._selection.add(item)
        else:
            self._selection.discard(item)
        values[0] = "[x]" if checked else "[ ]"
        self.tree.item(item, values=values)

    def _toggle_item(self, item: str):
        if not item:
            return
        self._set_checked(item, not self._selection.contains(item))
        self._selection_changed()

    def _on_tree_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        column = self.tree.identify_column(event.x)
        if region == "heading" and column == "#1":
            self._select_all()
            return "break"
        item = self.tree.identify_row(event.y)
        if item and region == "cell" and column == "#1":
            self.tree.focus(item)
            self.tree.selection_set(item)
            self._toggle_item(item)
            return "break"
        return None

    def _toggle_focused_shortcut(self, _event):
        self._toggle_item(self.tree.focus())
        return "break"

    def _select_all_shortcut(self, _event):
        self._select_all()
        return "break"

    def _select_all(self):
        for item in self.tree.get_children():
            self._set_checked(item, True)
        self._selection_changed()

    def _clear_selection(self):
        for item in self.tree.get_children():
            self._set_checked(item, False)
        self._selection_changed()

    def _selected_items(self) -> list[tuple[str, str]]:
        selected = []
        for item in self.tree.get_children():
            if self._selection.contains(item):
                values = self.tree.item(item, "values")
                selected.append((str(values[1]), str(values[2])))
        return selected

    def _selected_paths(self) -> list[str]:
        return [path for category, path in self._selected_items() if category != "空文件夹"]

    def _selection_changed(self):
        items = self._selected_items()
        files = sum(category != "空文件夹" for category, _path in items)
        self.selection_status.set(f"已勾选 {len(items)} 项（文件 {files} 个）")

    def _locate_path(self, raw_path: str):
        path = Path(raw_path)
        if not path.exists():
            messagebox.showwarning("文件不存在", f"该项目可能已被移动或删除：\n{path}", parent=self.root)
            return
        try:
            if sys.platform == "win32":
                if path.is_dir():
                    subprocess.Popen(["explorer.exe", str(path)])
                else:
                    subprocess.Popen(["explorer.exe", f"/select,{path}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])
        except OSError as exc:
            messagebox.showerror("定位失败", str(exc), parent=self.root)

    def _locate_selected(self):
        paths = self._selected_paths()
        if len(paths) != 1:
            messagebox.showinfo("提示", "定位时请只勾选一个文件或文件夹。", parent=self.root)
            return
        self._locate_path(paths[0])

    def _on_tree_double_click(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.focus(item)
            self.tree.selection_set(item)
            self._locate_path(str(self.tree.item(item, "values")[2]))

    def _delete_selected(self):
        items = self._selected_items()
        paths = [path for category, path in items if category != "空文件夹"]
        directories = sum(category == "空文件夹" for category, _path in items)
        if not paths:
            messagebox.showinfo("提示", "请先勾选要删除的文件；空文件夹不会被此操作删除。", parent=self.root)
            return
        detail = f"确定将勾选的 {len(paths)} 个文件移入系统回收站吗？"
        if directories:
            detail += f"\n另有 {directories} 个空文件夹已勾选，将被跳过。"
        detail += "\n文件可从回收站恢复。"
        if not messagebox.askyesno("确认批量删除", detail, parent=self.root):
            return

        def done(deleted):
            messagebox.showinfo("删除完成", f"已将 {len(deleted)} 个文件移入系统回收站。", parent=self.root)
            self._scan()

        self._run_background(lambda: delete_files(paths), done, "删除")


def main():
    root = tk.Tk()
    WinDiskCareApp(root)
    root.mainloop()
