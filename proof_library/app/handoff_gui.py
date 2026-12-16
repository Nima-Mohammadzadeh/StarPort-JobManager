"""V2.24 desktop window: proofs on hold from the Label Spec Builder (administrator Proof Monitor)."""
from __future__ import annotations
import os, subprocess, sys
from datetime import date
from pathlib import Path

import proof_handoff as ph


def _open(path):
    if os.name == 'nt':
        os.startfile(str(path))  # noqa: S606 - local PDF viewer
    else:
        subprocess.Popen(['xdg-open' if sys.platform != 'darwin' else 'open', str(path)])


def desktop(parent, book, root, on_publish=lambda: None):
    import tkinter as tk
    from tkinter import ttk, messagebox, simpledialog, filedialog
    from branding import set_window_icon
    w = tk.Toplevel(parent); set_window_icon(w)
    w.title(__import__('version').title('Proofs on hold')); w.geometry('1100x560'); w.minsize(820, 420)
    body = ttk.Frame(w, padding=16); body.pack(fill='both', expand=True)
    ttk.Label(body, text='Proofs on hold', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
    ttk.Label(body, text='Made in the Label Spec Builder and waiting for customer approval. QA cannot see them until you '
                         'approve and publish. Publishing replaces the proof in "Replaces" and archives its PDF.',
              wraplength=1000, style='Muted.TLabel').pack(anchor='w', pady=(2, 8))
    show_all = tk.BooleanVar(value=False)
    cols = ('id', 'customer', 'item', 'size', 'replaces', 'status', 'sent', 'missing')
    tree = ttk.Treeview(body, columns=cols, show='headings', height=12, selectmode='browse')
    for col, label, width in zip(cols, ('Proof ID', 'Customer', 'UPC / Item', 'Size', 'Replaces', 'Status', 'Sent', 'Missing on proof'),
                                 (150, 170, 130, 90, 150, 170, 140, 260)):
        tree.heading(col, text=label); tree.column(col, width=width, minwidth=60)
    tree.pack(fill='both', expand=True)
    status = tk.StringVar(value='')
    ttk.Label(body, textvariable=status, wraplength=1000).pack(anchor='w', pady=6)
    jobs = {}

    def refresh(msg=''):
        tree.delete(*tree.get_children()); jobs.clear()
        try:
            items = ph.list_jobs(root, None if show_all.get() else ph.HOLDING)
        except OSError as e:
            status.set(f'Proofs on hold folder unavailable: {e}'); return
        for j in items:
            jobs[j['id']] = j
            tree.insert('', 'end', iid=j['id'], values=(j['id'], j.get('customer', ''), j.get('item', ''), j.get('size', ''),
                        j.get('replaces') or 'New item', ph.STATUS_TEXT.get(j.get('status'), j.get('status')),
                        j.get('updated_at', ''), ', '.join(j.get('missing') or []) or 'Nothing'))
        held = sum(j.get('status') == ph.HOLDING for j in items)
        status.set(msg or (f'{held} proof(s) on hold.' if held else 'No proofs on hold.'))

    def chosen():
        sel = tree.selection()
        if not sel:
            messagebox.showinfo('Proofs on hold', 'Select a proof first.', parent=w); return None
        return jobs.get(sel[0])

    def open_pdf():
        j = chosen()
        if j:
            try:
                _open(ph.proof_path(root, j['id']))
            except OSError as e:
                messagebox.showerror('Open proof', str(e), parent=w)

    def approve(signed=False):
        j = chosen()
        if not j:
            return
        if j.get('status') != ph.HOLDING:
            messagebox.showinfo('Proofs on hold', f"{j['id']} is not on hold.", parent=w); return
        signed_pdf = None
        if signed:
            path = filedialog.askopenfilename(parent=w, title=f"Customer's signed copy of {j['id']}", filetypes=[('PDF', '*.pdf')])
            if not path:
                return
            signed_pdf = Path(path).read_bytes()
        on = simpledialog.askstring('Customer approval date', 'Enter the actual customer approval date (YYYY-MM-DD).',
                                    initialvalue=j.get('approval_date') or date.today().isoformat(), parent=w)
        if not on:
            return
        who = simpledialog.askstring('Approved by', 'Customer contact who approved it (optional).',
                                     initialvalue=j.get('approved_by', ''), parent=w) or ''
        rep = j.get('replaces')
        what = f"replace {rep} (its PDF is archived)" if rep else 'add it as a new item'
        if not messagebox.askyesno('Approve and publish',
                                   f"The customer approved this exact proof, {j['id']}, for {j.get('customer')} / {j.get('item')}.\n\n"
                                   f"Publish it to QA and {what}?", parent=w):
            return
        notes = []
        try:
            done = ph.release(book, root, j['id'], approval_date=on, approved_by=who, confirmed=True,
                              signed_pdf=signed_pdf, by='Proof Monitor', on_warning=notes.append)
        except Exception as e:
            messagebox.showerror('Not published', str(e), parent=w); return
        on_publish()
        r = done['published'].get('replaced')
        refresh(f"Published {j['id']}" + (f', replacing {r}.' if r else ' as a new item.') + (' ' + ' '.join(notes) if notes else ''))

    def take_off():
        j = chosen()
        if not j:
            return
        reason = simpledialog.askstring('Take off hold', f"Why is {j['id']} no longer needed? (optional)", parent=w)
        if reason is None:
            return
        try:
            ph.cancel(root, j['id'], reason, by='Proof Monitor')
        except Exception as e:
            messagebox.showerror('Proofs on hold', str(e), parent=w); return
        refresh(f"{j['id']} taken off hold. Its files stay in {ph.FOLDER}.")

    bar = ttk.Frame(body); bar.pack(fill='x')
    ttk.Button(bar, text='Open proof PDF', command=open_pdf).pack(side='left', padx=(0, 6))
    ttk.Button(bar, text='Approve and publish', command=approve).pack(side='left', padx=6)
    ttk.Button(bar, text="Publish customer's signed copy…", command=lambda: approve(True)).pack(side='left', padx=6)
    ttk.Button(bar, text='Take off hold', command=take_off).pack(side='left', padx=6)
    ttk.Checkbutton(bar, text='Show published and cancelled', variable=show_all, command=refresh).pack(side='left', padx=12)
    ttk.Button(bar, text='Refresh', command=refresh).pack(side='right')
    ttk.Button(bar, text='Close', command=w.destroy).pack(side='right', padx=6)
    tree.bind('<Double-1>', lambda e: open_pdf())
    refresh()
    return w
