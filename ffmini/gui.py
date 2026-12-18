"""Minimal grayscale tkinter GUI."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont

from . import command as C
from . import dnd, encoders
from .runner import Job, probe

BG, FG, MUTED, LINE, FIELD = "#f2f2f2", "#333333", "#888888", "#bbbbbb", "#ffffff"
DETECTING = "偵測中…"


def _fmt_time(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m:02}:{s:02}"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.info: dict | None = None
        self.job: Job | None = None
        self.job_started = 0.0
        self.output_auto = True
        self.generated = ""
        self.done_output = ""
        self.encoders = [encoders.CPU_ENCODER]

        root.title("ffmini")
        root.configure(bg=BG)
        root.minsize(560, 520)
        self._style()

        self.v_input = tk.StringVar()
        self.v_output = tk.StringVar()
        self.v_encoder = tk.StringVar(value=DETECTING)
        self.v_quality = tk.StringVar(value="中")
        self.v_res = tk.StringVar(value="原始")
        self.v_fps = tk.StringVar(value="原始")
        self.v_audio = tk.StringVar(value="AAC 128k")
        self.v_fix_pts = tk.BooleanVar(value=True)
        self.v_fix_genpts = tk.BooleanVar(value=False)
        self.v_fix_err = tk.BooleanVar(value=False)
        self.v_info = tk.StringVar(value="選擇或拖曳檔案到視窗")
        self.v_status = tk.StringVar(value="")
        self.v_edited = tk.StringVar(value="")

        self._layout()

        for v in (self.v_encoder, self.v_quality, self.v_res, self.v_fps,
                  self.v_audio, self.v_fix_pts, self.v_fix_genpts,
                  self.v_fix_err, self.v_output):
            v.trace_add("write", lambda *_: self.refresh())
        self.refresh()

        threading.Thread(target=self._detect_encoders, daemon=True).start()
        root.update_idletasks()
        dnd.enable(root, self._on_drop)

    # ---------- look ----------
    def _style(self):
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            f = tkfont.nametofont(name)
            if "Microsoft JhengHei UI" in tkfont.families():
                f.configure(family="Microsoft JhengHei UI")
            f.configure(size=10)
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD,
                    bordercolor=LINE, lightcolor=BG, darkcolor=BG,
                    troughcolor="#e2e2e2", focuscolor=LINE,
                    selectbackground="#d0d0d0", selectforeground=FG)
        s.configure("TButton", padding=(10, 4), background="#e6e6e6")
        s.map("TButton", background=[("active", "#dadada"),
                                     ("disabled", BG)],
              foreground=[("disabled", MUTED)])
        s.configure("Primary.TButton", background="#444444", foreground="#ffffff")
        s.map("Primary.TButton", background=[("active", "#222222"),
                                             ("disabled", "#aaaaaa")])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", padding=(14, 4), background="#e2e2e2")
        s.map("TNotebook.Tab", background=[("selected", BG)])
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Error.TLabel", foreground="#111111",
                    font=(tkfont.nametofont("TkDefaultFont").actual("family"), 10, "bold"))
        s.configure("TCombobox", arrowcolor=FG)
        # clam paints readonly+focus as white text on blue; keep it grayscale
        # (overriding only the background would leave white-on-white text).
        s.map("TCombobox",
              foreground=[("readonly", "focus", FG)],
              fieldbackground=[("readonly", "focus", "#e6e6e6"),
                               ("readonly", FIELD)],
              selectbackground=[("readonly", "focus", "#e6e6e6"),
                                ("readonly", FIELD)],
              selectforeground=[("readonly", FG)])
        s.configure("Horizontal.TProgressbar", background="#666666",
                    bordercolor=LINE, lightcolor="#666666", darkcolor="#666666")

    def _layout(self):
        pad = dict(padx=12)
        top = ttk.Frame(self.root)
        top.pack(fill="x", pady=(12, 0), **pad)
        top.columnconfigure(1, weight=1)

        ttk.Label(top, text="輸入").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.v_input, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=6)
        ttk.Button(top, text="選擇…", command=self.pick_input).grid(row=0, column=2)
        ttk.Label(top, textvariable=self.v_info, style="Muted.TLabel").grid(
            row=1, column=1, sticky="w", padx=6, pady=(2, 6))

        ttk.Label(top, text="輸出").grid(row=2, column=0, sticky="w")
        out = ttk.Entry(top, textvariable=self.v_output)
        out.grid(row=2, column=1, sticky="ew", padx=6)
        out.bind("<Key>", lambda e: self._manual_output())
        ttk.Button(top, text="另存…", command=self.pick_output).grid(row=2, column=2)
        self.v_out_err = tk.StringVar()
        self.lbl_out_err = ttk.Label(top, textvariable=self.v_out_err,
                                     style="Error.TLabel")
        self.lbl_out_err.grid(row=3, column=1, sticky="w", padx=6, pady=(2, 0))
        self.lbl_out_err.grid_remove()

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="x", pady=12, **pad)
        enc = ttk.Frame(self.nb, padding=10)
        fix = ttk.Frame(self.nb, padding=10)
        self.nb.add(enc, text="轉檔")
        self.nb.add(fix, text="修正")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._mode_changed())

        def row(parent, r, label, var, values):
            ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", pady=3)
            cb = ttk.Combobox(parent, textvariable=var, values=values,
                              state="readonly", width=16)
            cb.grid(row=r, column=1, sticky="w", padx=8, pady=3)
            return cb

        self.cb_encoder = row(enc, 0, "編碼器", self.v_encoder, [DETECTING])
        row(enc, 1, "畫質", self.v_quality, list(C.QUALITY))
        row(enc, 2, "解析度", self.v_res, list(C.RESOLUTION))
        row(enc, 3, "FPS", self.v_fps, list(C.FPS))
        row(enc, 4, "音訊", self.v_audio, ["AAC 128k", "複製"])
        ttk.Label(enc, text="解析度只縮不放；全部「原始」即為純重編碼",
                  style="Muted.TLabel").grid(row=5, column=0, columnspan=2,
                                             sticky="w", pady=(6, 0))

        checks = [
            (self.v_fix_pts, "音訊時間戳歸零", "開頭影音不同步、開頭無聲（OBS／直播錄影常見）"),
            (self.v_fix_genpts, "重建時間戳", "時間戳缺漏或跳動、無法拖曳進度"),
            (self.v_fix_err, "忽略損毀資料", "讀到一半就報錯中斷的檔案"),
        ]
        for i, (var, text, hint) in enumerate(checks):
            ttk.Checkbutton(fix, text=text, variable=var).grid(
                row=i, column=0, sticky="w", pady=3)
            ttk.Label(fix, text=hint, style="Muted.TLabel").grid(
                row=i, column=1, sticky="w", padx=10)
        ttk.Label(fix, text="畫面一律不重編碼；全不勾＝只重新封裝成 mp4",
                  style="Muted.TLabel").grid(row=3, column=0, columnspan=2,
                                             sticky="w", pady=(6, 0))

        head = ttk.Frame(self.root)
        head.pack(fill="x", **pad)
        ttk.Label(head, text="指令").pack(side="left")
        ttk.Label(head, textvariable=self.v_edited, style="Muted.TLabel").pack(
            side="left", padx=8)
        ttk.Button(head, text="還原", command=self.reset_command).pack(side="right")

        self.txt = tk.Text(self.root, height=6, wrap="word", relief="flat",
                           bg=FIELD, fg=FG, insertbackground=FG,
                           highlightthickness=1, highlightbackground=LINE,
                           highlightcolor=MUTED, padx=8, pady=6,
                           font=("Consolas", 10))
        self.txt.pack(fill="both", expand=True, pady=(4, 10), **pad)
        self.txt.bind("<KeyRelease>", lambda e: self._check_edited())

        bar = ttk.Frame(self.root)
        bar.pack(fill="x", **pad)
        ttk.Button(bar, text="複製指令", command=self.copy).pack(side="left")
        self.btn_open = ttk.Button(bar, text="開啟位置", command=self.open_location,
                                   state="disabled")
        self.btn_open.pack(side="left", padx=6)
        self.btn_run = ttk.Button(bar, text="執行", style="Primary.TButton",
                                  command=self.run_or_cancel)
        self.btn_run.pack(side="right")

        self.pb = ttk.Progressbar(self.root, mode="determinate", maximum=100)
        self.pb.pack(fill="x", pady=(10, 4), **pad)
        ttk.Label(self.root, textvariable=self.v_status, style="Muted.TLabel",
                  wraplength=540, justify="left").pack(fill="x", pady=(0, 12), **pad)

    # ---------- state ----------
    @property
    def mode(self) -> str:
        return C.FIX if self.nb.index("current") == 1 else C.ENCODE

    def options(self) -> C.Options:
        enc = self.v_encoder.get()
        return C.Options(
            input=self.v_input.get(), output=self.v_output.get(), mode=self.mode,
            encoder=enc if enc in self.encoders else encoders.CPU_ENCODER,
            quality=C.QUALITY[self.v_quality.get()],
            height=C.RESOLUTION[self.v_res.get()],
            fps=C.FPS[self.v_fps.get()],
            audio_copy=self.v_audio.get() == "複製",
            fix_audio_pts=self.v_fix_pts.get(),
            fix_genpts=self.v_fix_genpts.get(),
            fix_ignore_err=self.v_fix_err.get(),
        )

    def refresh(self):
        if self.output_auto and self.v_input.get():
            want = C.default_output(self.v_input.get(), C.SUFFIX[self.mode])
            if self.v_output.get() != want:
                self.v_output.set(want)  # triggers refresh again
                return
        self.generated = C.to_string(C.build(self.options()))
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", self.generated)
        self._check_edited()
        self._validate()

    def validation_error(self) -> str | None:
        """None if runnable; "" if not runnable but nothing to complain about."""
        src, out = self.v_input.get().strip(), self.v_output.get().strip()
        if not src:
            return ""
        if not out:
            return "請指定輸出檔案"
        if os.path.normcase(os.path.abspath(out)) == os.path.normcase(
                os.path.abspath(src)):
            return "輸出不能和輸入相同"
        return None

    def _validate(self):
        err = self.validation_error()
        self.v_out_err.set(err or "")
        if err:
            self.lbl_out_err.grid()
        else:
            self.lbl_out_err.grid_remove()
        if not self.job:  # while running, the button is "取消" and stays enabled
            self.btn_run.configure(state="disabled" if err is not None else "normal")

    def current_text(self) -> str:
        return self.txt.get("1.0", "end").strip()

    def _check_edited(self):
        self.v_edited.set("已手動修改" if self.current_text() != self.generated else "")

    def reset_command(self):
        self.refresh()

    def _mode_changed(self):
        self.refresh()

    def _manual_output(self):
        self.output_auto = False

    def _detect_encoders(self):
        found = encoders.detect()
        self.root.after(0, self._encoders_ready, found)

    def _encoders_ready(self, found: list[str]):
        self.encoders = found
        self.cb_encoder.configure(values=found)
        if self.v_encoder.get() not in found:
            self.v_encoder.set(found[0])

    # ---------- actions ----------
    def pick_input(self):
        path = filedialog.askopenfilename(
            title="選擇影片",
            filetypes=[("影片", "*.mp4 *.mkv *.mov *.avi *.flv *.ts *.webm *.m4v *.wmv"),
                       ("所有檔案", "*.*")])
        if path:
            self.set_input(path)

    def _on_drop(self, paths: list[str]):
        files = [p for p in paths if os.path.isfile(p)]
        if not files:
            return
        if self.job:
            self.v_status.set("執行中，無法更換輸入檔")
            return
        self.set_input(files[0])

    def set_input(self, path: str):
        path = os.path.normpath(path)
        self.output_auto = True
        self.v_input.set(path)
        self.info = probe(path)
        self.v_info.set(self._describe(self.info))
        self.refresh()

    @staticmethod
    def _describe(info: dict | None) -> str:
        if not info:
            return "無法讀取檔案資訊"
        parts = []
        if info["width"]:
            parts.append(f"{info['width']}×{info['height']}")
        if info["fps"]:
            parts.append(f"{info['fps']:g} fps")
        if info["duration"]:
            parts.append(_fmt_time(info["duration"]))
        parts.append("有音訊" if info["audio"] else "無音訊")
        return " · ".join(parts)

    def pick_output(self):
        cur = self.v_output.get()
        path = filedialog.asksaveasfilename(
            title="輸出檔案", defaultextension=".mp4",
            filetypes=[("MP4", "*.mp4")],
            initialdir=os.path.dirname(cur) or None,
            initialfile=os.path.basename(cur) or None)
        if path:
            self.output_auto = False
            self.v_output.set(os.path.normpath(path))

    def open_location(self):
        path = self.done_output
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", path])
        elif path and os.path.isdir(os.path.dirname(path)):
            os.startfile(os.path.dirname(path))

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.current_text())
        self.v_status.set("已複製指令")

    def run_or_cancel(self):
        if self.job:
            self.job.cancel()
            self.v_status.set("取消中…")
            return
        self.start()

    def start(self):
        if self.validation_error() is not None:
            self._validate()
            return
        out = self.v_output.get()
        if os.path.exists(out) and not messagebox.askyesno(
                "ffmini", f"{os.path.basename(out)} 已存在，要覆蓋嗎？"):
            return

        text = self.current_text()
        self.edited_run = text != self.generated
        cmd = text if self.edited_run else C.build(self.options())
        self.run_opts = self.options()
        try:
            self.job = Job(cmd)
        except OSError as e:
            messagebox.showerror("ffmini", f"無法執行 ffmpeg：{e}")
            return
        self.job_started = time.monotonic()
        self.btn_open.configure(state="disabled")
        self.pb["value"] = 0
        self.btn_run.configure(text="取消", style="TButton")
        self.v_status.set("執行中…")
        self.root.after(100, self._poll)

    def _poll(self):
        job = self.job
        if not job:
            return
        done = None
        while not job.events.empty():
            ev = job.events.get()
            if ev[0] == "progress":
                self._progress(ev[1])
            else:
                done = ev
        if done:
            self._finished(*done[1:])
        else:
            self.root.after(200, self._poll)

    def _progress(self, sec: float):
        total = (self.info or {}).get("duration") or 0
        if total <= 0:
            self.v_status.set(f"執行中… {_fmt_time(sec)}")
            return
        pct = min(100.0, sec / total * 100)
        self.pb["value"] = pct
        elapsed = time.monotonic() - self.job_started
        eta = elapsed / pct * (100 - pct) if pct > 0.5 else None
        msg = f"{pct:.0f}%"
        if eta is not None:
            msg += f" · 剩餘約 {_fmt_time(eta)}"
        self.v_status.set(msg)

    def _finished(self, code: int, tail: str, cancelled: bool):
        self.job = None
        self.btn_run.configure(text="執行", style="Primary.TButton")
        self._validate()
        out = self.run_opts.output
        if code == 0 and not cancelled:
            self.pb["value"] = 100
            self.v_status.set(f"完成 · {_fmt_time(time.monotonic() - self.job_started)} · {out}")
            self.done_output = out
            self.btn_open.configure(state="normal")
            return
        # cancelled or failed: drop the incomplete output
        self.pb["value"] = 0
        if not self.edited_run and out and os.path.exists(out):
            try:
                os.remove(out)
            except OSError:
                pass
        if cancelled:
            self.v_status.set("已取消")
            return
        self.v_status.set("失敗：\n" + "\n".join(tail.splitlines()[-4:]))
        o = self.run_opts
        if (not self.edited_run and o.mode == C.ENCODE
                and encoders.is_gpu(o.encoder)
                and messagebox.askyesno("ffmini", f"{o.encoder} 編碼失敗，改用 libx264 重試？")):
            self.v_encoder.set(encoders.CPU_ENCODER)
            self.start()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
