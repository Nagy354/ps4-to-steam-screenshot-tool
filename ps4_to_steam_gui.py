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

from PIL import Image, ImageDraw, ImageFilter, ImageOps

import ps4_to_steam_core as core
from ui_assets import LOGO
from ui_theme import Theme, enable_dpi_awareness

APP_TITLE = "PS4-to-Steam Screenshot Tool"
DEFAULT_STEAM_PATH = r"C:\Program Files (x86)\Steam"

# A strip of slide film on a light table. The dates are burnt into the pictures, like old cameras did.
PALETTE = {
    "bg": "#f7f9f8", "text": "#141414", "dim": "#59605e", "line": "#8d9592",
    "accent": "#d4470b", "on_accent": "#ffffff", "ok": "#17703a", "warn": "#9a5300", "err": "#c2200f",
}
FILM, UNEXPOSED, EDGE_PRINT = "#131211", "#25211e", "#ff9a3c"
FONTS = ("Bahnschrift", "Barlow", "Segoe UI", "DejaVu Sans")
THUMB_W, THUMB_H = 160, 90          # 16:9, design pixels
PITCH, EDGE = 170, 31               # one frame to the next; the strip above and below the pictures
# Seven-segment digits: top, top right, bottom right, bottom, bottom left, top left, middle
SEGMENTS = {"0": "1111110", "1": "0110000", "2": "1101101", "3": "1111001", "4": "0110011", "5": "1011011",
            "6": "1011111", "7": "1110000", "8": "1111111", "9": "1111011", "-": "0000001"}
MAX_PREVIEWS = 12
NO_DATE = datetime.min

EMPTY_LOG = "Every picture is listed here as it's converted."


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.withdraw()                     # show it once it's fully drawn
        self.title(APP_TITLE)
        self.ui = Theme(self, PALETTE, FONTS, LOGO, size=(800, 680), smallest=(700, 590))

        # The worker threads never touch widgets directly (Tkinter isn't
        # thread-safe). They put messages on this queue and the main thread
        # applies them in _drain_log_queue.
        self._log_queue: "queue.Queue[tuple]" = queue.Queue()
        self._worker: threading.Thread | None = None

        # screenshot previews
        self._scan_id = 0                   # results of older scans are ignored
        self._scan_timer: str | None = None
        self._previews: list[tuple] = []    # (image, name, has a date)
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
        side = s(28)

        top = ui.frame(self, fill="x", padx=side, pady=(s(20), s(16)))
        ui.label(top, "PS4 to Steam", 34, style="bold").pack(anchor="w")
        ui.label(top, "Puts your PS4 screenshots into Steam with the dates they were taken.", 16).pack(anchor="w")
        source = ui.frame(top, fill="x", pady=(s(14), 0))
        source.columnconfigure(1, weight=1)
        ui.label(source, "Screenshots").grid(row=0, column=0, padx=(0, s(12)))
        self.source_entry = ui.line(source, self.source_folder_var)
        self.source_entry.grid(row=0, column=1, sticky="ew")
        ui.button(source, "Choose folder…", self._browse_source_folder).grid(row=0, column=2, padx=(s(12), 0))

        # the film runs off both sides of the table
        self.strip = tk.Canvas(self, height=s(THUMB_H + 2 * EDGE), bg=FILM, bd=0, highlightthickness=0)
        self.strip.pack(fill="x")
        self.strip.bind("<Configure>", lambda _e: self._draw_strip())
        self.strip.bind("<Button-1>", lambda _e: None if self._file_count else self._browse_source_folder())

        page = ui.frame(self, fill="both", expand=True, padx=side, pady=(s(18), s(16)))
        form = ui.frame(page, fill="x")
        form.columnconfigure(1, weight=1)
        ui.label(form, "Steam folder").grid(row=0, column=0, sticky="w", padx=(0, s(12)), pady=s(5))
        self.steam_entry = ui.line(form, self.steam_path_var)
        self.steam_entry.grid(row=0, column=1, sticky="ew")
        ui.button(form, "Choose folder…", self._browse_steam_path).grid(row=0, column=2, sticky="ew", padx=(s(12), 0))
        ui.label(form, "UserData ID").grid(row=1, column=0, sticky="w", padx=(0, s(12)), pady=s(5))
        ids = ui.frame(form)
        ids.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.user_id_combo = ttk.Combobox(ids, textvariable=self.user_id_var, values=[], width=13, font=ui.font())
        self.user_id_combo.pack(side="left")
        ui.button(ids, "Refresh", self.refresh_user_ids).pack(side="left", padx=(s(8), s(26)))
        ui.label(ids, "Game's App ID").pack(side="left", padx=(0, s(10)))
        self.app_id_entry = ui.line(ids, self.app_id_var, 9)
        self.app_id_entry.pack(side="left")
        ui.label(ids, "the number in its store address", 14, "dim").pack(side="left", padx=s(10))

        opts = ui.frame(page, fill="x", pady=(s(12), 0))
        for text, var in (("Close Steam first", self.close_steam_var),
                          ("Reopen Steam when done", self.reopen_steam_var),
                          ("Open the output folder", self.open_folder_var)):
            ttk.Checkbutton(opts, text=text, variable=var).pack(side="left", padx=(0, s(22)))

        act = ui.frame(page, fill="x", pady=(s(16), s(14)))
        self.convert_btn = ui.button(act, "Convert screenshots", self._start_conversion, main=True)
        self.convert_btn.pack(side="right")
        left = ui.frame(act, side="left", fill="x", expand=True, padx=(0, s(22)))
        self.status = ui.label(left, self.status_var, 16)
        self.status.pack(anchor="w", pady=(0, s(6)))
        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x")

        self.log_text = ui.log(page, EMPTY_LOG, height=4)
        self._set_status("Choose your screenshots folder to start.")

    def _set_status(self, text: str, colour: str = "text") -> None:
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
            date = core.extract_date_from_filename(path.name, fallback=NO_DATE)
            try:
                data = self._thumbnail(path, w, h, date)
            except Exception:  # noqa: BLE001 - an unreadable picture just gets an empty frame
                data = None
            game = re.split(r"_\d{8}", path.stem)[0]
            self._log_queue.put(("preview", scan_id, data, game, date != NO_DATE))

    def _thumbnail(self, path: Path, w: int, h: int, date: datetime) -> str:
        with Image.open(path) as img:
            img.draft("RGB", (w * 2, h * 2))      # fast path for big JPEGs
            pic = ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS)
        self._stamp(pic, f"{date:%Y %m %d  %H:%M}" if date != NO_DATE else "---- -- --  --:--")
        buf = io.BytesIO()
        pic.save(buf, "PNG", compress_level=1)
        return base64.b64encode(buf.getvalue()).decode()

    def _stamp(self, pic: Image.Image, text: str) -> None:
        """Glowing orange digits in the corner, like a camera with a date back."""
        k = 4                                     # draw large, then shrink for smooth edges
        dw, dh, gap = (round(self.ui.k * v * k) for v in (5.2, 9.5, 1.9))
        size = (pic.width * k, pic.height * k)
        ink = Image.new("L", size, 0)
        d = ImageDraw.Draw(ink)
        step = {" ": .62, ":": .5}
        x = size[0] - round(self.ui.k * 7 * k) - sum(round((dw + gap) * step.get(c, 1)) for c in text) + gap
        y, t = size[1] - round(self.ui.k * 7 * k) - dh, max(2, round(self.ui.k * 1.35 * k))
        mid = y + dh // 2
        for c in text:
            if c == ":":
                for dot in (y + dh * .3, y + dh * .72):
                    d.rectangle((x, dot - t * .6, x + t * 1.1, dot + t * .6), fill=255)
            elif c != " ":
                r_, b_ = x + dw, y + dh
                bars = ((x + t * .6, y, r_ - t * .6, y + t), (r_ - t, y + t * .6, r_, mid - t * .2),
                        (r_ - t, mid + t * .2, r_, b_ - t * .6), (x + t * .6, b_ - t, r_ - t * .6, b_),
                        (x, mid + t * .2, x + t, b_ - t * .6), (x, y + t * .6, x + t, mid - t * .2),
                        (x + t * .6, mid - t * .5, r_ - t * .6, mid + t * .5))
                for on, bar in zip(SEGMENTS[c], bars):
                    if on == "1":
                        d.rectangle(bar, fill=255)
            x += round((dw + gap) * step.get(c, 1))
        ink = ink.resize(pic.size, Image.LANCZOS)
        glow = ink.filter(ImageFilter.GaussianBlur(self.ui.k * 2.2)).point(lambda v: min(255, round(v * 1.7)))
        pic.paste((205, 62, 0), mask=glow)
        pic.paste((255, 176, 84), mask=ink)

    def _draw_strip(self) -> None:
        c, ui, s = self.strip, self.ui, self.ui.s
        c.delete("all")
        width, h, y = c.winfo_width(), s(THUMB_H), s(EDGE)
        if width < 10:
            return
        w, pitch, left = s(THUMB_W), s(PITCH), s(28)
        bottom = y + h + s(EDGE)
        # eight sprocket holes per picture, as on 35 mm film
        x = left - pitch
        while x < width:
            for i in range(8):
                hx = x + pitch * (i + .5) / 8 - s(5)
                for hy in (s(16), y + h + s(5)):
                    c.create_rectangle(hx, hy, hx + s(7), hy + s(10), fill=PALETTE["bg"], width=0)
            x += pitch
        edge = ui.font(11.5, "bold")
        fits = (width - left) // pitch + 1                 # the last one may run off the table
        shown = self._previews if self._file_count else []
        for i in range(-1, fits):
            fx = left + i * pitch
            c.create_rectangle(fx, y, fx + w, y + h, fill=UNEXPOSED, width=0)
            if i < 0 or i >= len(shown):
                continue
            img, name, dated = shown[i]
            if img:
                c.create_image(fx, y, image=img, anchor="nw")
            name = name if len(name) < 25 else name[:23] + "…"
            c.create_text(fx + s(3), s(8), text=name, anchor="w", font=edge, fill=EDGE_PRINT)
            c.create_text(fx + s(3), bottom - s(8), text=str(i + 1), anchor="w", font=edge, fill=EDGE_PRINT)
            if not dated:
                c.create_text(fx + w - s(3), bottom - s(8), text="no date, will use today", anchor="e", font=edge, fill="#ffffff")
        c.configure(cursor="" if self._file_count else "hand2")
        if not self._file_count:
            words = ("There are no .jpg, .png or .bmp pictures in that folder" if self._file_count == 0
                     else "Click to choose the folder with your PS4 screenshots")
            c.create_rectangle(0, y, width, y + h, fill=FILM, width=0)
            c.create_text(width // 2, y + h // 2, text=words, font=ui.font(18), fill=EDGE_PRINT)
        else:
            whole = max(1, (width - left) // pitch)
            if self._file_count > whole:                   # how many more are on the rest of the roll
                note = c.create_text(width - s(12), y + h // 2, anchor="e", font=ui.font(17, "bold"), fill="#ffffff",
                                     text=f"{self._file_count - whole} more")
                x1, y1, _, y2 = c.bbox(note)
                c.create_rectangle(x1 - s(12), y1 - s(5), width, y2 + s(5), fill=FILM, width=0)
                c.tag_raise(note)

    def _found(self, count: int) -> None:
        self._file_count = count
        noun = "screenshot" if count == 1 else "screenshots"
        self.convert_btn.configure(text=f"Convert {count} {noun}" if count else "Convert screenshots")
        if count:
            self._set_status(f"{count} {noun} ready to convert.")
        else:
            self._set_status("Nothing to convert in that folder.", "warn")
        self._draw_strip()

    def _add_preview(self, data: str | None, name: str, dated: bool) -> None:
        self._previews.append((tk.PhotoImage(master=self, data=data) if data else None, name, dated))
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

    def _fail(self, message: str, field) -> bool:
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
