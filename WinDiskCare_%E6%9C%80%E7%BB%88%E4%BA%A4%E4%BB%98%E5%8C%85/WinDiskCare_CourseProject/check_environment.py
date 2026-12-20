import sys
import tkinter as tk
print(f'Python: {sys.version.split()[0]}')
try:
    root = tk.Tk(); root.withdraw(); root.update(); root.destroy()
    print('图形环境: 可用')
except Exception as exc:
    print(f'图形环境: 不可用 ({exc})')
    raise SystemExit(1)
