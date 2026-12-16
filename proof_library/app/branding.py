"""Local assets only; no extra runtime dependencies."""
import os
from pathlib import Path
ASSETS=Path(__file__).resolve().parent/'assets'
APP_ID='ProofLibrary.Encoding.QA'
def set_app_id():
    if os.name=='nt':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
def set_window_icon(win):
    import tkinter as tk  # only the desktop windows need Tk; the browser host does not
    set_app_id()
    win._proof_icon=tk.PhotoImage(master=win,file=str(ASSETS/'icon.png'))
    win.iconphoto(True,win._proof_icon)
    if os.name=='nt':win.iconbitmap(default=str(ASSETS/'proof_library.ico'))
def header_mark(parent,bg):
    import tkinter as tk
    image=tk.PhotoImage(master=parent,file=str(ASSETS/'header.png'))
    label=tk.Label(parent,image=image,bg=bg,borderwidth=0);label.image=image
    label.pack(side='left',padx=(0,12));return label
def show_splash(root):
    import tkinter as tk
    root.withdraw();s=tk.Toplevel(root);s.overrideredirect(True);s.configure(bg='#102c3d')
    set_window_icon(s)
    img=tk.PhotoImage(master=s,file=str(ASSETS/'splash.png'));s._logo=img
    tk.Label(s,image=img,bg='#102c3d').pack(padx=30,pady=(12,0))
    tk.Label(s,text='Checking bundled packages…',fg='white',bg='#102c3d',font=('Segoe UI',11)).pack(pady=(0,18))
    s.update_idletasks();w,h=s.winfo_reqwidth(),s.winfo_reqheight();s.geometry(f'{w}x{h}+{(s.winfo_screenwidth()-w)//2}+{(s.winfo_screenheight()-h)//2}');s.update();return s
