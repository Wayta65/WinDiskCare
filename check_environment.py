import sys
import tkinter as tk

print(f"Python: {sys.version.split()[0]}")
root = tk.Tk()
root.withdraw()
root.update()
root.destroy()
print("Tkinter GUI: available")
