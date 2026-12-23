"""
Small dark theme for Tkinter: rounded cards, fields and buttons, sharp text on
high-DPI screens and a dark title bar. Standard library only.

    enable_dpi_awareness()              # before the window is created
    ui = Theme(root, PALETTE, LOGO, size=(860, 800), smallest=(760, 640))
"""
from __future__ import annotations

import os
import sys
import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont
from tkinter import ttk


def enable_dpi_awareness(app_id: str = "") -> None:
    """Without this Windows stretches the window and the text looks blurry."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    if app_id:  # own taskbar icon when run from source
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except (AttributeError, OSError):
            pass


def _rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


@lru_cache(maxsize=None)
def mix(a: str, b: str, t: float) -> str:
    """Colour `t` of the way from a to b."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b)))


class Theme:
    """Palette keys: bg, card, field, line, text, dim, accent, on_accent, ok, warn, err."""

    def __init__(self, root: tk.Tk, palette: dict, logo: dict | None = None,
                 size: tuple = (800, 600), smallest: tuple = (600, 400)) -> None:
        self.root = root
        self.p = palette
        self._images: list[tk.PhotoImage] = []   # Tk drops images nobody references
        scale = os.environ.get("UI_SCALE")
        if scale:
            self.k = float(scale)
        else:
            self.k = root.winfo_fpixels("1i") / 96 if sys.platform == "win32" else 1.0
        # shrink a little rather than run off a small screen
        self.k = min(self.k, root.winfo_screenheight() * .9 / size[1], root.winfo_screenwidth() * .96 / size[0])

        families = set(tkfont.families(root))
        real = lambda n: n in families and tkfont.Font(root, family=n, size=12).actual("family") == n
        pick = lambda *names: next((n for n in names if real(n)), names[-1])
        # "Segoe UI Variable" is the Windows 11 system font; Windows 10 only has "Segoe UI"
        self.sans = pick("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Open Sans", "DejaVu Sans")
        self.mono = pick("Cascadia Mono", "Consolas", "DejaVu Sans Mono")

        self._logo = {n: tk.PhotoImage(master=root, data=d) for n, d in (logo or {}).items()}
        if self._logo:
            root.iconphoto(True, *[self._logo[n] for n in (128, 64, 48, 32, 16) if n in self._logo])
        root.configure(bg=palette["bg"])
        self._size_window(*size, *smallest)
        self._style()
        self._dark_title_bar()

    # -------------------------------------------------------------- helpers
    def s(self, px: float) -> int:
        """Design pixels (at 100%) to screen pixels."""
        return max(1, round(px * self.k))

    def font(self, px: int = 13, weight: str = "normal", mono: bool = False) -> tuple:
        return (self.mono if mono else self.sans, -self.s(px), weight)

    def logo(self, px: int) -> tk.PhotoImage | None:
        if not self._logo:
            return None
        want = self.s(px)
        return self._logo[min(self._logo, key=lambda n: (abs(n - want), n))]

    def _size_window(self, width: int, height: int, min_width: int, min_height: int) -> None:
        r, w, h = self.root, self.s(width), self.s(height)
        left = (r.winfo_screenwidth() - w) // 2
        top = max(0, (r.winfo_screenheight() - h) // 2 - self.s(28))    # room for the taskbar
        r.geometry(f"{w}x{h}+{left}+{top}")
        r.minsize(self.s(min_width), self.s(min_height))

    def rounded(self, size: float, radius: float, fill: str, behind: str,
                border: str | None = None, bw: float = 1.0, mark=None) -> tk.PhotoImage:
        """A smooth rounded square, used as a stretchable background. `mark(x, y)`
        can return 0..1 to draw a tick or dot in `on_accent` on top."""
        n, r, b = self.s(size), radius * self.k, max(1.0, bw * self.k)
        img = tk.PhotoImage(master=self.root, width=n, height=n)
        half, rows = n / 2, []
        for y in range(n):
            row = []
            for x in range(n):
                dx, dy = abs(x + .5 - half) - (half - r), abs(y + .5 - half) - (half - r)
                d = (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** .5 + min(max(dx, dy), 0) - r
                if d < -b - 1 and not mark:
                    row.append(fill)
                    continue
                if d > 1:
                    row.append(behind)
                    continue
                outer = round(min(1.0, max(0.0, .5 - d)), 2)
                c = fill
                if border:
                    c = mix(border, fill, round(min(1.0, max(0.0, .5 - (d + b))), 2))
                if mark:
                    c = mix(c, self.p["on_accent"], round(mark((x + .5) / n, (y + .5) / n), 2))
                row.append(mix(behind, c, outer))
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        self._images.append(img)
        return img

    def _wide(self, img: tk.PhotoImage, border: int, w: int, h: int) -> tk.PhotoImage:
        """The same rounded square with a much larger middle. ttk fills a widget by
        stamping the middle of its image over and over, so a tiny middle means
        thousands of stamps for one card, and a window that lags."""
        n = img.width()
        big = tk.PhotoImage(master=self.root, width=2 * border + self.s(w), height=2 * border + self.s(h))
        cuts = lambda total: ((0, border), (border, total - border), (total - border, total))
        for (sx1, sx2), (x1, x2) in zip(cuts(n), cuts(big.width())):
            for (sy1, sy2), (y1, y2) in zip(cuts(n), cuts(big.height())):
                self.root.tk.call(big, "copy", img, "-from", sx1, sy1, sx2, sy2, "-to", x1, y1, x2, y2)
        self._images.append(big)
        return big

    def _box(self, name: str, size: int, border: int, middle: tuple, base: tuple, **states) -> None:
        """Register a stretchable background. `base` and each state are arguments for
        rounded() after the size; `middle` is about how large the widget usually gets."""
        b = self.s(border)
        image = lambda look: self._wide(self.rounded(size, *look), b, *middle)
        self.st.element_create(name, "image", image(base), *[(k, image(v)) for k, v in states.items()],
                               border=b, padding=0, width=2 * b + 1, height=2 * b + 1, sticky="nsew")

    # ---------------------------------------------------------------- style
    def _style(self) -> None:
        p, s, root = self.p, self.s, self.root
        st = self.st = ttk.Style(root)
        st.theme_use("clam")
        card, field = p["card"], p["field"]
        body = self.font(13)
        for named in ("TkDefaultFont", "TkTextFont"):    # entries ignore the style's font
            tkfont.nametofont(named, root).configure(family=self.sans, size=-s(13), weight="normal")
        st.configure(".", background=p["bg"], foreground=p["text"], font=body, borderwidth=0,
                     focuscolor=p["accent"], troughcolor=p["field"], insertcolor=p["text"],
                     selectbackground=p["accent"], selectforeground=p["on_accent"])

        # cards
        self._box("Card.bg", 32, 13, (820, 200), (12, card, p["bg"], p["line"]))
        st.layout("Card.TFrame", [("Card.bg", {"sticky": "nsew"})])
        st.configure("In.TFrame", background=card)

        # text
        st.configure("TLabel", background=p["bg"])
        for name, bg in (("", p["bg"]), ("In.", card)):
            st.configure(f"{name}TLabel", background=bg)
            st.configure(f"Dim.{name}TLabel", background=bg, foreground=p["dim"], font=self.font(12))
            st.configure(f"Head.{name}TLabel", background=bg, font=self.font(14, "bold"))
        st.configure("Title.TLabel", font=self.font(21, "bold"))

        # entries and dropdowns
        line, focus = mix(p["line"], p["text"], .12), p["accent"]
        for el in ("Round.field", "RoundCombo.field"):
            self._box(el, 26, 9, (640, 16), (7, field, card, line), focus=(7, field, card, focus, 1.6))
        pad = (s(11), s(6), s(11), s(7))
        st.layout("TEntry", [("Round.field", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        st.configure("TEntry", padding=pad, fieldbackground=field, foreground=p["text"])
        st.element_create("Round.arrow", "image", self._chevron(field), sticky="")
        st.element_create("Round.gap", "image", self._gap(8), sticky="")
        st.layout("TCombobox", [("RoundCombo.field", {"sticky": "nsew", "children": [
            ("Round.gap", {"side": "right", "sticky": ""}),
            ("Round.arrow", {"side": "right", "sticky": ""}),
            ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
        st.configure("TCombobox", padding=pad, fieldbackground=field, foreground=p["text"])
        for k, v in (("background", field), ("foreground", p["text"]), ("font", body),
                     ("selectBackground", p["accent"]), ("selectForeground", p["on_accent"]),
                     ("borderWidth", 0), ("highlightThickness", 0)):
            root.option_add(f"*TCombobox*Listbox.{k}", v)

        # buttons
        def button(style, element, fill, text, behind, border, size, weight="normal", padx=14, pady=6):
            hover, press = mix(fill, "#ffffff", .12), mix(fill, "#000000", .15)
            off = mix(fill, behind, .65)
            ring = mix(p["accent"], "#ffffff", .55)
            self._box(element, 28, 10, (170, 20), (8, fill, behind, border),
                      disabled=(8, off, behind, None), pressed=(8, press, behind, border),
                      active=(8, hover, behind, border), focus=(8, fill, behind, ring, 1.6))
            st.layout(style, [(element, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
            st.configure(style, foreground=text, background=fill, font=self.font(size, weight),
                         padding=(s(padx), s(pady)), anchor="center")
            st.map(style, foreground=[("disabled", mix(text, off, .45))],
                   background=[("disabled", off), ("pressed", press), ("active", hover)])

        soft = mix(card, p["text"], .10)
        button("TButton", "Soft.btn", soft, p["text"], card, mix(card, p["text"], .18), 13)
        button("Accent.TButton", "Accent.btn", p["accent"], p["on_accent"], p["bg"], None, 14, "bold", 22, 8)

        # checkboxes and radio buttons
        tick = self._tick
        dot = lambda x, y: min(1.0, max(0.0, (.22 - ((x - .5) ** 2 + (y - .5) ** 2) ** .5) * 18 * self.k + .5))
        for kind, radius, mark in (("Checkbutton", 5, tick), ("Radiobutton", 9, dot)):
            for prefix, bg in (("", p["bg"]), ("In.", card)):
                el = f"{prefix or 'Out.'}{kind}.mark"
                st.element_create(
                    el, "image", self.rounded(18, radius, field, bg, line, 1.3),
                    ("selected", self.rounded(18, radius, p["accent"], bg, None, mark=mark)),
                    ("focus", self.rounded(18, radius, field, bg, focus, 1.6)),
                    sticky="w")
                st.element_create(f"{el}.space", "image", self._gap(8), sticky="")
                name = f"{prefix}T{kind}"
                st.layout(name, [(f"{kind}.padding", {"sticky": "nsew", "children": [
                    (el, {"side": "left", "sticky": ""}),
                    (f"{el}.space", {"side": "left", "sticky": ""}),
                    (f"{kind}.label", {"side": "left", "sticky": "nsew"})]})])
                st.configure(name, background=bg, foreground=p["text"], padding=(0, s(3), s(16), s(3)))
                st.configure(name, font=body)
                st.map(name, background=[("active", bg)])

        # progress bar and scrollbar
        for part, colour in (("trough", mix(p["bg"], p["text"], .11)), ("pbar", p["accent"])):
            flat = self.rounded(6, 3, colour, p["bg"])
            st.element_create(f"Slim.Horizontal.{part}", "image", self._wide(flat, s(3) - 1, 480, 2),
                              border=s(3) - 1, padding=0, width=2 * s(3), height=s(6), sticky="ew")
        st.layout("Horizontal.TProgressbar", [("Slim.Horizontal.trough", {"sticky": "ew", "children": [
            ("Slim.Horizontal.pbar", {"side": "left", "sticky": ""})]})])
        st.configure("Horizontal.TProgressbar", background=p["bg"], borderwidth=0)
        for way, middle in (("Vertical", (2, 240)), ("Horizontal", (900, 2))):
            thumb, hot, none = (self._wide(self.rounded(8, 4, mix(field, p["text"], t), field), s(4) - 1, *middle)
                                for t in (.28, .45, 0))           # none: nothing to scroll
            st.element_create(f"Slim.{way}.thumb", "image", thumb, ("disabled", none), ("active", hot),
                              border=s(4) - 1, padding=0, width=s(8), height=s(8), sticky="nsew")
            st.layout(f"{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {"sticky": "nsew", "children": [
                (f"Slim.{way}.thumb", {"expand": "1", "sticky": "nsew"})]})])
            st.configure(f"{way}.TScrollbar", troughcolor=field, background=field, borderwidth=0,
                         bordercolor=field, lightcolor=field, darkcolor=field)

    @staticmethod
    def _segment(x, y, ax, ay, bx, by) -> float:
        t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
        return ((x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2) ** .5

    def _tick(self, x, y) -> float:
        d = min(self._segment(x, y, .27, .52, .43, .68), self._segment(x, y, .43, .68, .74, .33))
        return min(1.0, max(0.0, (.062 - d) * 18 * self.k + .5))

    def _gap(self, px: int) -> tk.PhotoImage:
        """Empty space between two parts of a widget."""
        img = tk.PhotoImage(master=self.root, width=self.s(px), height=1)
        self._images.append(img)
        return img

    def _chevron(self, behind: str) -> tk.PhotoImage:
        n = self.s(14)
        img = tk.PhotoImage(master=self.root, width=n, height=n)
        rows = []
        for y in range(n):
            row = []
            for x in range(n):
                u, v = (x + .5) / n, (y + .5) / n
                d = min(self._segment(u, v, .18, .36, .50, .68), self._segment(u, v, .50, .68, .82, .36))
                row.append(mix(behind, self.p["dim"], min(1.0, max(0.0, (.065 - d) * n + .5))))
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        self._images.append(img)
        return img

    # -------------------------------------------------------------- widgets
    def card(self, parent, title: str = "", hint: str = "", pad: int = 14) -> tuple[ttk.Frame, ttk.Frame]:
        """A rounded card. Returns (outer, inner): place the outer, fill the inner."""
        outer = ttk.Frame(parent, style="Card.TFrame", padding=(self.s(pad + 2), self.s(pad - 2)))
        inner = ttk.Frame(outer, style="In.TFrame")
        if title:
            head = ttk.Frame(outer, style="In.TFrame")
            head.pack(fill="x", pady=(0, self.s(6)))
            ttk.Label(head, text=title, style="Head.In.TLabel").pack(side="left")
            if hint:
                ttk.Label(head, text=hint, style="Dim.In.TLabel").pack(side="left", padx=self.s(10))
        inner.pack(fill="both", expand=True)
        return outer, inner

    def log(self, parent, placeholder: str, height: int = 5) -> tk.Text:
        """Read-only text area in its own card, with a scrollbar that hides when
        it isn't needed. Colour tags: ok, warn, err, note."""
        p, s = self.p, self.s
        name = "Log.TFrame"
        if "Log.bg" not in self.st.element_names():
            self._box("Log.bg", 32, 13, (820, 260), (12, p["field"], p["bg"], p["line"]))
            self.st.layout(name, [("Log.bg", {"sticky": "nsew"})])
        frame = ttk.Frame(parent, style=name, padding=(s(14), s(10), s(8), s(10)))
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, height=height, state="disabled", wrap="word", font=self.font(12, mono=True),
                       bg=p["field"], fg=mix(p["text"], p["field"], .12), bd=0, highlightthickness=0,
                       insertwidth=0, selectbackground=p["accent"], selectforeground=p["on_accent"],
                       spacing1=s(1), spacing3=s(2), padx=0, pady=0)
        bar = ttk.Scrollbar(frame, command=text.yview)

        def moved(first, last):
            if float(first) <= 0 and float(last) >= 1:
                bar.pack_forget()
            elif not bar.winfo_ismapped():
                bar.pack(side="right", fill="y", padx=(s(6), 0), before=text)
            bar.set(first, last)

        text.configure(yscrollcommand=moved)
        text.pack(side="left", fill="both", expand=True)
        for tag, colour in (("ok", p["ok"]), ("warn", p["warn"]), ("err", p["err"]), ("note", p["dim"])):
            text.tag_configure(tag, foreground=colour)
        self.set_log(text, placeholder, "note")
        return text

    @staticmethod
    def set_log(text: tk.Text, content: str, tag: str = "") -> None:
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("end", content, tag)
        text.configure(state="disabled")

    def _dark_title_bar(self) -> None:
        if sys.platform != "win32":
            return
        import ctypes
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            put = lambda attr, value: ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(ctypes.c_int(value)), 4)
            put(20, 1)                                   # dark title bar (Windows 10 2004+)
            r, g, b = _rgb(self.p["bg"])
            put(35, r | g << 8 | b << 16)                # match the window colour (Windows 11)
        except (AttributeError, OSError):
            pass
