from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

from .core import scan_directory, quarantine_files, list_quarantined, restore_file, export_csv

class WinDiskCareApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title('WinDiskCare - 本地磁盘空间管理')
        self.root.geometry('980x650')
        self.result = None
        self._build()

    def _build(self):
        top = ttk.Frame(self.root, padding=10); top.pack(fill='x')
        ttk.Label(top, text='扫描目录').pack(side='left')
        self.path_var = tk.StringVar(value=str(Path.home()))
        ttk.Entry(top, textvariable=self.path_var, width=65).pack(side='left', padx=6, fill='x', expand=True)
        ttk.Button(top, text='浏览', command=self._browse).pack(side='left')
        ttk.Label(top, text='大文件阈值(MB)').pack(side='left', padx=(12, 3))
        self.threshold = tk.StringVar(value='100')
        ttk.Entry(top, textvariable=self.threshold, width=8).pack(side='left')
        self.scan_button = ttk.Button(top, text='开始扫描', command=self._scan); self.scan_button.pack(side='left', padx=6)
        self.status = tk.StringVar(value='请选择目录并开始扫描')
        ttk.Label(self.root, textvariable=self.status, padding=(10, 2)).pack(fill='x')
        self.summary = tk.StringVar(value='尚无扫描结果')
        ttk.Label(self.root, textvariable=self.summary, padding=10).pack(fill='x')
        cols = ('category', 'path')
        self.tree = ttk.Treeview(self.root, columns=cols, show='headings', selectmode='extended')
        self.tree.heading('category', text='类别'); self.tree.heading('path', text='路径')
        self.tree.column('category', width=130, stretch=False); self.tree.column('path', width=780)
        frame = ttk.Frame(self.root); frame.pack(fill='both', expand=True, padx=10, pady=5)
        self.tree.master = self.tree.master
        self.tree.pack(in_=frame, side='left', fill='both', expand=True)
        sy = ttk.Scrollbar(frame, orient='vertical', command=self.tree.yview); sy.pack(side='right', fill='y'); self.tree.configure(yscrollcommand=sy.set)
        bottom = ttk.Frame(self.root, padding=10); bottom.pack(fill='x')
        ttk.Button(bottom, text='隔离选中文件', command=self._quarantine).pack(side='left')
        ttk.Button(bottom, text='查看/恢复隔离区', command=self._restore_window).pack(side='left', padx=6)
        ttk.Button(bottom, text='导出 CSV', command=self._export).pack(side='left')

    def _browse(self):
        chosen = filedialog.askdirectory()
        if chosen: self.path_var.set(chosen)

    def _scan(self):
        try: threshold = float(self.threshold.get())
        except ValueError:
            messagebox.showerror('输入错误', '大文件阈值必须是数字'); return
        self.scan_button.configure(state='disabled'); self.status.set('正在扫描，请稍候…')
        def worker():
            try: result = scan_directory(self.path_var.get(), threshold); error = None
            except Exception as exc: result, error = None, exc
            self.root.after(0, lambda: self._scan_done(result, error))
        threading.Thread(target=worker, daemon=True).start()

    def _scan_done(self, result, error):
        self.scan_button.configure(state='normal')
        if error:
            self.status.set('扫描失败'); messagebox.showerror('扫描失败', str(error)); return
        self.result = result
        for item in self.tree.get_children(): self.tree.delete(item)
        for category, paths in [('重复文件', [p for g in result.duplicate_groups for p in g]), ('大文件', result.large_files), ('空文件', result.empty_files), ('空文件夹', result.empty_dirs)]:
            for path in paths: self.tree.insert('', 'end', values=(category, path))
        self.summary.set(f'扫描文件 {result.files_scanned} 个 | 重复组 {len(result.duplicate_groups)} 组 | 预计可释放 {result.reclaimable_bytes / 1024 / 1024:.2f} MB | 空文件 {len(result.empty_files)} 个 | 空目录 {len(result.empty_dirs)} 个')
        self.status.set(f'扫描完成；访问错误 {len(result.errors)} 项')

    def _quarantine(self):
        selected = self.tree.selection()
        paths = [self.tree.item(x, 'values')[1] for x in selected]
        if not paths: messagebox.showinfo('提示', '请先选择文件'); return
        if not messagebox.askyesno('确认隔离', f'将 {len(paths)} 个选中文件移动到隔离区？可稍后恢复。'): return
        try:
            quarantine_files(paths); messagebox.showinfo('完成', '文件已移入隔离区'); self._scan()
        except Exception as exc: messagebox.showerror('隔离失败', str(exc))

    def _restore_window(self):
        win = tk.Toplevel(self.root); win.title('隔离区'); win.geometry('760x400')
        tree = ttk.Treeview(win, columns=('id','path','time'), show='headings', selectmode='browse')
        for col, title, width in [('id','ID',180),('path','原始路径',440),('time','隔离时间',130)]: tree.heading(col,text=title); tree.column(col,width=width)
        tree.pack(fill='both', expand=True, padx=8, pady=8)
        try:
            items = list_quarantined()
            for item in items: tree.insert('', 'end', values=(item['id'], item['original_path'], item['time']))
        except Exception as exc: messagebox.showerror('读取失败', str(exc), parent=win); return
        def restore():
            chosen = tree.selection()
            if not chosen: return
            item_id = tree.item(chosen[0], 'values')[0]
            try: restore_file(item_id); tree.delete(chosen[0]); messagebox.showinfo('完成','已恢复文件',parent=win)
            except Exception as exc: messagebox.showerror('恢复失败',str(exc),parent=win)
        ttk.Button(win, text='恢复选中项', command=restore).pack(pady=8)

    def _export(self):
        if self.result is None: messagebox.showinfo('提示','请先完成扫描'); return
        dest = filedialog.asksaveasfilename(defaultextension='.csv', filetypes=[('CSV','*.csv')])
        if not dest: return
        try: export_csv(self.result, dest); messagebox.showinfo('完成',f'已导出：{dest}')
        except Exception as exc: messagebox.showerror('导出失败',str(exc))


def main():
    root = tk.Tk(); WinDiskCareApp(root); root.mainloop()
