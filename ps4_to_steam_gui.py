"""
PS4-to-Steam Screenshot Tool - GUI front end.

Run directly with `python ps4_to_steam_gui.py`, or build a portable
Windows .exe with build_exe.bat (see README.md).
"""
from __future__ import annotations

import base64
import io
import queue
import re
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, ttk

from PIL import Image, ImageDraw, ImageOps

import ps4_to_steam_core as core
from ui_assets import LOGO
from ui_theme import Theme, enable_dpi_awareness, mix

APP_TITLE = "PS4-to-Steam Screenshot Tool"
DEFAULT_STEAM_PATH = r"C:\Program Files (x86)\Steam"

PALETTE = {
    "bg": "#101826", "card": "#182336", "field": "#0c1320", "line": "#25344d",
    "text": "#e9eff9", "dim": "#8c9db8", "accent": "#4d9fff", "on_accent": "#061a33",
    "ok": "#4fd3a0", "warn": "#f3c05f", "err": "#ff8478",
}
THUMB_W, THUMB_H = 148, 83          # 16:9, design pixels
MAX_PREVIEWS = 12
NO_DATE = datetime.min

EMPTY_LOG = "Every file is listed here as it's converted."


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.withdraw()                     # show it once it's fully drawn
        self.title(APP_TITLE)
        self.ui = Theme(self, PALETTE, LOGO, size=(780, 700), smallest=(660, 600))

        # The worker threads never touch widgets directly (Tkinter isn't
        # thread-safe). They put messages on this queue and the main thread
        # applies them in _drain_log_queue.
        self._log_queue: "queue.Queue[tuple]" = queue.Queue()
        self._worker: threading.Thread | None = None

        # screenshot previews
        self._scan_id = 0                   # results of older scans are ignored
        self._scan_timer: str | None = None
        self._previews: list[tuple] = []    # (image, date text, has a date)
        self._file_count: int | None = None

        cfg = core.load_config()

        # ---------------------------------------------------------- vars
        self.steam_path_var = tk.StringVar(
            value=cfg.get("steam_path") or str(core.detect_steam_path() or DEFAULT_STEAM_PATH)
        )
        self.user_id_var = tk.StringVar(value=cfg.get("user_id", ""))
        self.app_id_var = tk.StringVar(value=cfg.get("app_id", ""))
        self.source_folder_var = tk.StringVar(value="")
        self.close_steam_var = tk.BooleanVar(value=True)
        self.reopen_steam_var = tk.BooleanVar(value=True)
        self.open_folder_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="")

        self._build_widgets()
        self.source_folder_var.trace_add("write", lambda *_: self._schedule_scan())
        self.refresh_user_ids(initial=True)
        self.after(100, self._drain_log_queue)
        self.deiconify()

    # ------------------------------------------------------------------ UI
    def _build_widgets(self) -> None:
        ui, s = self.ui, self.ui.s
        page = ttk.Frame(self, padding=(s(22), s(16), s(22), s(18)))
        page.pack(fill="both", expand=True)

        # header
        head = ttk.Frame(page)
        head.pack(fill="x", pady=(0, s(14)))
        tk.Label(head, image=ui.logo(48), bg=PALETTE["bg"], bd=0).pack(side="left", padx=(0, s(14)))
        words = ttk.Frame(head)
        words.pack(side="left")
        ttk.Label(words, text="PS4-to-Steam Screenshot Tool", style="Title.TLabel").pack(anchor="w")
        ttk.Label(words, text="Moves your PS4 screenshots into Steam with their original dates",
                  style="Dim.TLabel").pack(anchor="w")

        # screenshots, with a preview of what was found
        shots, box = ui.card(page, "Screenshots")
        shots.pack(fill="x", pady=(0, s(12)))
        box.columnconfigure(0, weight=1)
        self.source_entry = ttk.Entry(box, textvariable=self.source_folder_var)
        self.source_entry.grid(row=0, column=0, sticky="ew")
        ttk.Button(box, text="Browse…", command=self._browse_source_folder).grid(row=0, column=1, padx=(s(8), 0))
        self.strip = tk.Canvas(box, height=s(THUMB_H + 24), bg=PALETTE["card"], bd=0, highlightthickness=0)
        self.strip.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(s(10), 0))
        self.strip.bind("<Configure>", lambda _e: self._draw_strip())
        self.strip.bind("<Button-1>", lambda _e: None if self._file_count else self._browse_source_folder())

        # Steam
        steam, form = ui.card(page, "Steam")
        steam.pack(fill="x", pady=(0, s(12)))
        form.columnconfigure(1, weight=1)

        def label(row, text):
            ttk.Label(form, text=text, style="In.TLabel").grid(row=row, column=0, sticky="w", padx=(0, s(14)))

        gap = s(3)
        label(0, "Install folder")
        self.steam_entry = ttk.Entry(form, textvariable=self.steam_path_var)
        self.steam_entry.grid(row=0, column=1, sticky="ew", pady=gap)
        ttk.Button(form, text="Browse…", command=self._browse_steam_path).grid(
            row=0, column=2, sticky="ew", padx=(s(8), 0))
        label(1, "UserData ID")
        self.user_id_combo = ttk.Combobox(form, textvariable=self.user_id_var, values=[])
        self.user_id_combo.grid(row=1, column=1, sticky="ew", pady=gap)
        ttk.Button(form, text="Refresh", command=lambda: self.refresh_user_ids()).grid(
            row=1, column=2, sticky="ew", padx=(s(8), 0))
        label(2, "Game's App ID")
        game = ttk.Frame(form, style="In.TFrame")
        game.grid(row=2, column=1, columnspan=2, sticky="ew", pady=gap)
        self.app_id_entry = ttk.Entry(game, textvariable=self.app_id_var, width=12)
        self.app_id_entry.pack(side="left")
        ttk.Label(game, text="The number in the game's store URL, e.g. 268910",
                  style="Dim.In.TLabel").pack(side="left", padx=s(12))

        # options
        opts = ttk.Frame(page)
        opts.pack(fill="x", pady=(0, s(10)))
        for text, var in (("Close Steam first", self.close_steam_var),
                          ("Reopen Steam when done", self.reopen_steam_var),
                          ("Open the output folder", self.open_folder_var)):
            ttk.Checkbutton(opts, text=text, variable=var).pack(side="left", padx=(0, s(10)))

        # action
        act = ttk.Frame(page)
        act.pack(fill="x", pady=(0, s(12)))
        self.convert_btn = ttk.Button(act, text="Convert screenshots", style="Accent.TButton",
                                      command=self._start_conversion)
        self.convert_btn.pack(side="right")
        left = ttk.Frame(act)
        left.pack(side="left", fill="x", expand=True, padx=(0, s(18)))
        self.status = ttk.Label(left, textvariable=self.status_var, style="Dim.TLabel")
        self.status.pack(anchor="w", pady=(0, s(5)))
        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x")

        self.log_text = ui.log(page, EMPTY_LOG)
        self._set_status("Choose your screenshots folder to start.")

    def _set_status(self, text: str, colour: str = "dim") -> None:
        self.status_var.set(text)
        self.status.configure(foreground=PALETTE[colour])

    # ------------------------------------------------------------ previews
    def _schedule_scan(self) -> None:
        if self._scan_timer:
            self.after_cancel(self._scan_timer)
        self._scan_timer = self.after(250, self._scan)

    def _scan(self) -> None:
        """List the folder and load the first few pictures in the background."""
        self._scan_timer = None
        self._scan_id += 1
        self._previews, self._file_count = [], None
        text = self.source_folder_var.get().strip()
        folder = Path(text)
        if text and folder.is_dir():
            threading.Thread(target=self._load_previews, args=(self._scan_id, folder), daemon=True).start()
        else:
            self._draw_strip()

    def _load_previews(self, scan_id: int, folder: Path) -> None:
        try:
            files = sorted(p for p in folder.iterdir()
                           if p.is_file() and p.suffix.lower() in core.SUPPORTED_EXTENSIONS)
        except OSError:
            files = []
        self._log_queue.put(("found", scan_id, len(files)))
        w, h = self.ui.s(THUMB_W), self.ui.s(THUMB_H)
        for path in files[:MAX_PREVIEWS]:
            if scan_id != self._scan_id:
                return
            try:
                data = self._thumbnail(path, w, h)
            except Exception:  # noqa: BLE001 - an unreadable picture just gets an empty tile
                data = None
            date = core.extract_date_from_filename(path.name, fallback=NO_DATE)
            self._log_queue.put(("preview", scan_id, data, date))

    def _thumbnail(self, path: Path, w: int, h: int) -> str:
        with Image.open(path) as img:
            img.draft("RGB", (w * 2, h * 2))      # fast path for big JPEGs
            pic = ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS)
        mask = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), self.ui.s(7) * 4, fill=255)
        out = Image.new("RGB", (w, h), PALETTE["card"])
        out.paste(pic, mask=mask.resize((w, h), Image.LANCZOS))
        buf = io.BytesIO()
        out.save(buf, "PNG", compress_level=1)
        return base64.b64encode(buf.getvalue()).decode()

    def _draw_strip(self) -> None:
        c, ui, s = self.strip, self.ui, self.ui.s
        c.delete("all")
        width, h = c.winfo_width(), s(THUMB_H)
        if width < 10:
            return
        if not self._file_count:
            c.create_rectangle(1, 1, width - 2, s(THUMB_H + 24) - 2, dash=(4, 4),
                               outline=mix(PALETTE["line"], PALETTE["text"], .15))
            empty = self._file_count == 0
            c.create_text(width // 2, s(THUMB_H + 24) // 2, font=ui.font(13),
                          fill=PALETTE["warn" if empty else "dim"],
                          text="No .jpg, .png or .bmp pictures in that folder" if empty
                          else "Click to choose the folder with your PS4 screenshots")
            c.configure(cursor="hand2")
            return
        c.configure(cursor="")
        gap, w = s(10), s(THUMB_W)
        fits = max(1, (width + gap) // (w + gap))
        more = self._file_count > fits
        show = self._previews[:fits - 1 if more else fits]
        for i, (img, date, dated) in enumerate(show):
            x = i * (w + gap)
            if img:
                c.create_image(x, 0, image=img, anchor="nw")
            else:
                c.create_rectangle(x, 0, x + w, h, fill=PALETTE["field"], width=0)
            c.create_text(x + s(2), h + s(6), text=date, anchor="nw", font=ui.font(12),
                          fill=PALETTE["text" if dated else "warn"])
        if more and len(show) == fits - 1:
            x = (fits - 1) * (w + gap)
            c.create_text(x + s(6), h // 2, anchor="w", font=ui.font(14, "bold"), fill=PALETTE["dim"],
                          text=f"+{self._file_count - len(show)} more")

    def _found(self, count: int) -> None:
        self._file_count = count
        noun = "screenshot" if count == 1 else "screenshots"
        self.convert_btn.configure(text=f"Convert {count} {noun}" if count else "Convert screenshots")
        if count:
            self._set_status(f"{count} {noun} ready to convert.")
        else:
            self._set_status("Nothing to convert in that folder.", "warn")
        self._draw_strip()

    def _add_preview(self, data: str | None, date: datetime) -> None:
        dated = date != NO_DATE
        text = f"{date.day} {date:%b %Y}, {date:%H:%M}" if dated else "No date, uses today"
        self._previews.append((tk.PhotoImage(master=self, data=data) if data else None, text, dated))
        self._draw_strip()

    # --------------------------------------------------------------- events
    def _browse_steam_path(self) -> None:
        chosen = filedialog.askdirectory(title="Select your Steam install folder")
        if chosen:
            self.steam_path_var.set(chosen)
            self.refresh_user_ids()

    def _browse_source_folder(self) -> None:
        chosen = filedialog.askdirectory(title="Select the folder of PS4 screenshots")
        if chosen:
            self.source_folder_var.set(chosen)

    def refresh_user_ids(self, initial: bool = False) -> None:
        steam_path = Path(self.steam_path_var.get())
        ids = core.list_userdata_ids(steam_path) if steam_path.exists() else []
        self.user_id_combo["values"] = ids
        if ids and (initial and not self.user_id_var.get() or self.user_id_var.get() not in ids and not self.user_id_var.get()):
            self.user_id_var.set(ids[0])

    def _log(self, message: str) -> None:
        self._log_queue.put(("log", message))

    def _drain_log_queue(self, reschedule: bool = True) -> None:
        try:
            while True:
                kind, *args = self._log_queue.get_nowait()
                if kind == "log":
                    line = args[0]
                    tag = next((t for mark, t in (("[OK]", "ok"), ("[DONE]", "ok"), ("[WARNING]", "warn"),
                                                  ("[ERROR]", "err"), ("[FATAL]", "err"), ("[ACTION]", "note"))
                                if line.startswith(mark)), "")
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", line + "\n", tag)
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "progress":
                    self._set_progress(*args)
                elif kind == "found" and args[0] == self._scan_id:
                    self._found(args[1])
                elif kind == "preview" and args[0] == self._scan_id:
                    self._add_preview(*args[1:])
                elif kind == "finished":
                    self.convert_btn.configure(state="normal")
                    if args:
                        self._set_status(*args)
        except queue.Empty:
            pass
        if reschedule:
            self.after(100, self._drain_log_queue)

    def _set_progress(self, done: int, total: int) -> None:
        self.progress["maximum"] = total
        self.progress["value"] = done
        self._set_status(f"Converting {done} of {total}…")

    def _fail(self, message: str, field: ttk.Entry) -> bool:
        self._set_status(message, "err")
        field.focus_set()
        return False

    def _validate_inputs(self) -> bool:
        """Checks the form. A problem is shown next to the button and its field gets the focus."""
        source = self.source_folder_var.get().strip()
        if not source or not Path(source).is_dir():
            return self._fail("Choose a folder of screenshots first.", self.source_entry)
        if not Path(self.steam_path_var.get()).exists():
            return self._fail("That Steam install folder doesn't exist.", self.steam_entry)
        if not re.fullmatch(r"\d+", self.user_id_var.get().strip()):
            return self._fail("Pick your Steam UserData ID. Refresh finds it for you.", self.user_id_combo)
        if not re.fullmatch(r"\d+", self.app_id_var.get().strip()):
            return self._fail("Enter the game's App ID, numbers only (e.g. 268910).", self.app_id_entry)
        return True

    def _start_conversion(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        if not self._validate_inputs():
            return

        # Read the form here: Tkinter variables belong to the main thread.
        job = {
            "steam_path": Path(self.steam_path_var.get()),
            "source": Path(self.source_folder_var.get().strip()),
            "user_id": self.user_id_var.get().strip(),
            "app_id": self.app_id_var.get().strip(),
            "close_steam": self.close_steam_var.get(),
            "reopen_steam": self.reopen_steam_var.get(),
            "open_folder": self.open_folder_var.get(),
        }
        core.save_config({"steam_path": str(job["steam_path"]), "user_id": job["user_id"], "app_id": job["app_id"]})

        self.convert_btn.configure(state="disabled")
        self.progress["value"] = 0
        self.ui.set_log(self.log_text, "")
        self._set_status("Starting…")

        self._worker = threading.Thread(target=self._run_conversion, args=(job,), daemon=True)
        self._worker.start()

    def _run_conversion(self, job: dict) -> None:
        steam_path = job["steam_path"]
        outcome = ("Something went wrong. See the list below.", "err")
        try:
            if job["close_steam"]:
                self._log("[ACTION] Closing Steam…")
                core.kill_steam()

            self._log("[ACTION] Converting screenshots…")
            results = core.process_folder(
                source_folder=job["source"],
                steam_path=steam_path,
                user_id=job["user_id"],
                app_id=job["app_id"],
                log=self._log,
                progress=lambda done, total: self._log_queue.put(("progress", done, total)),
            )

            ok = sum(1 for r in results if r.ok)
            failed = len(results) - ok
            self._log(f"[DONE] {ok} succeeded, {failed} failed, {len(results)} total.")
            if failed:
                outcome = (f"{ok} converted, {failed} failed. See the list below.", "warn")
            elif ok:
                outcome = (f"Done. {ok} converted and ready in Steam's screenshot uploader.", "ok")
            else:
                outcome = ("Nothing to convert in that folder.", "warn")

            if ok and job["open_folder"]:
                core.open_in_file_explorer(
                    core.build_screenshots_dir(steam_path, job["user_id"], job["app_id"])
                )
            if job["reopen_steam"]:
                self._log("[ACTION] Relaunching Steam…")
                core.launch_steam(steam_path)
        except Exception as exc:  # noqa: BLE001
            self._log(f"[FATAL] {exc}")
        finally:
            self._log_queue.put(("finished", *outcome))


def main() -> None:
    if sys.platform != "win32":
        # The tool still runs elsewhere for testing, but Steam's userdata
        # layout and file-locking behaviour are Windows-specific.
        pass
    enable_dpi_awareness("Nagy354.PS4ToSteamTool")
    App().mainloop()


if __name__ == "__main__":
    main()
