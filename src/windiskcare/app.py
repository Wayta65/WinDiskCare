from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from .core import delete_files, export_csv, list_quarantined, quarantine_files, restore_file, scan_directory


class WinDiskCareApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("WinDiskCare - 本地磁盘空间管理")
        self.root.geometry("1000x680")
        self.result = None
        self._busy = False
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
        columns = ("category", "path")
        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=10, pady=5)
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("category", text="类别")
        self.tree.heading("path", text="路径")
        self.tree.column("category", width=130, stretch=False)
        self.tree.column("path", width=800)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        bottom = ttk.Frame(self.root, padding=10)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="全选", command=self._select_all).pack(side="left")
        ttk.Button(bottom, text="取消选择", command=self._clear_selection).pack(side="left", padx=4)
        ttk.Button(bottom, text="定位文件", command=self._locate_selected).pack(side="left", padx=4)
        self.quarantine_button = ttk.Button(bottom, text="隔离选中文件", command=self._quarantine)
        self.quarantine_button.pack(side="left", padx=4)
        self.delete_button = ttk.Button(bottom, text="删除选中文件", command=self._delete_selected)
        self.delete_button.pack(side="left", padx=4)
        self.restore_button = ttk.Button(bottom, text="查看/恢复隔离区", command=self._restore_window)
        self.restore_button.pack(side="left", padx=6)
        ttk.Button(bottom, text="导出 CSV", command=self._export).pack(side="left")

    def _set_busy(self, busy: bool, message: str = ""):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.scan_button.configure(state=state)
        self.quarantine_button.configure(state=state)
        self.restore_button.configure(state=state)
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
        root_path = self.path_var.get()

        def done(result):
            self.result = result
            for item in self.tree.get_children():
                self.tree.delete(item)
            categories = [
                ("重复文件", [path for group in result.duplicate_groups for path in group]),
                ("大文件", result.large_files),
                ("空文件", result.empty_files),
                ("空文件夹", result.empty_dirs),
            ]
            for category, paths in categories:
                for path in paths:
                    self.tree.insert("", "end", values=(category, path))
            self.summary.set(
                f"扫描文件 {result.files_scanned} 个 | 重复组 {len(result.duplicate_groups)} 组 | "
                f"预计可释放 {result.reclaimable_bytes / 1024 / 1024:.2f} MB | "
                f"空文件 {len(result.empty_files)} 个 | 空目录 {len(result.empty_dirs)} 个"
            )
            self.status.set(f"扫描完成；访问错误 {len(result.errors)} 项")

        self._run_background(lambda: scan_directory(root_path, threshold), done, "扫描")


    def _select_all(self):
        self.tree.selection_set(self.tree.get_children())

    def _clear_selection(self):
        self.tree.selection_remove(self.tree.selection())

    def _selected_paths(self) -> list[str]:
        return [self.tree.item(item, "values")[1] for item in self.tree.selection()]

    def _locate_path(self, raw_path: str):
        path = Path(raw_path)
        if not path.exists():
            messagebox.showwarning("文件不存在", f"该文件可能已被移动或删除：\\n{path}", parent=self.root)
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer.exe", f"/select,{path}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
        except OSError as exc:
            messagebox.showerror("定位失败", str(exc), parent=self.root)

    def _locate_selected(self):
        paths = self._selected_paths()
        if not paths:
            messagebox.showinfo("提示", "请先选择一个文件", parent=self.root)
            return
        if len(paths) > 1:
            messagebox.showinfo("提示", "定位时请只选择一个文件。", parent=self.root)
            return
        self._locate_path(paths[0])

    def _on_tree_double_click(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        self._locate_path(self.tree.item(item, "values")[1])

    def _delete_selected(self):
        paths = self._selected_paths()
        if not paths:
            messagebox.showinfo("提示", "请先选择要删除的文件", parent=self.root)
            return
        if not messagebox.askyesno(
            "确认删除",
            f"确定将选中的 {len(paths)} 个文件移入 Windows 回收站吗？\\n"
            "文件不会被永久删除，之后可从回收站恢复。",
            parent=self.root,
        ):
            return

        def done(deleted):
            messagebox.showinfo("删除完成", f"已将 {len(deleted)} 个文件移入回收站。", parent=self.root)
            self._scan()

        self._run_background(lambda: delete_files(paths), done, "删除")

    def _quarantine(self):
        selected = self.tree.selection()
        paths = [self.tree.item(item, "values")[1] for item in selected]
        if not paths:
            messagebox.showinfo("提示", "请先选择文件", parent=self.root)
            return
        if not messagebox.askyesno("确认隔离", f"将 {len(paths)} 个选中文件移动到隔离区？可稍后恢复。", parent=self.root):
            return

        def done(tokens):
            messagebox.showinfo("完成", f"已隔离 {len(tokens)} 个文件。", parent=self.root)
            self._scan()

        self._run_background(lambda: quarantine_files(paths), done, "隔离")

    def _restore_window(self):
        win = tk.Toplevel(self.root)
        win.title("隔离区")
        win.geometry("780x420")
        columns = ("id", "path", "time")
        tree = ttk.Treeview(win, columns=columns, show="headings", selectmode="browse")
        for col, title, width in [("id", "ID", 180), ("path", "原始路径", 450), ("time", "隔离时间", 140)]:
            tree.heading(col, text=title)
            tree.column(col, width=width)
        tree.pack(fill="both", expand=True, padx=8, pady=8)
        try:
            for item in list_quarantined():
                tree.insert("", "end", values=(item["id"], item["original_path"], item["time"]))
        except Exception as exc:
            messagebox.showerror("读取失败", str(exc), parent=win)
            win.destroy()
            return

        restore_button = ttk.Button(win, text="恢复选中项")
        restore_button.pack(pady=8)

        def restore():
            chosen = tree.selection()
            if not chosen:
                messagebox.showinfo("提示", "请先选择一条隔离记录", parent=win)
                return
            item_id = tree.item(chosen[0], "values")[0]
            restore_button.configure(state="disabled")

            def worker():
                try:
                    restored, error = restore_file(item_id), None
                except Exception as exc:
                    restored, error = None, exc

                def finish():
                    restore_button.configure(state="normal")
                    if error:
                        messagebox.showerror("恢复失败", str(error), parent=win)
                    else:
                        tree.delete(chosen[0])
                        messagebox.showinfo("完成", f"已恢复文件：{restored}", parent=win)
                self.root.after(0, finish)

            threading.Thread(target=worker, daemon=True).start()

        restore_button.configure(command=restore)

    def _export(self):
        if self.result is None:
            messagebox.showinfo("提示", "请先完成扫描", parent=self.root)
            return
        destination = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv", filetypes=[("CSV", "*.csv")]
        )
        if not destination:
            return
        try:
            export_csv(self.result, destination)
            messagebox.showinfo("完成", f"已导出：{destination}", parent=self.root)
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self.root)


def main():
    root = tk.Tk()
    WinDiskCareApp(root)
    root.mainloop()
