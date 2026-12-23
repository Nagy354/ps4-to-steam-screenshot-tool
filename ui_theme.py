"""
Plain Tkinter look for my desktop tools: text on ruled lines, square buttons,
sharp on high-DPI screens. Nothing is a stretched picture, so the window stays
smooth while it's moved or resized. Standard library only.

    enable_dpi_awareness()              # before the window is created
    ui = Theme(root, PALETTE, ("Georgia", "Times New Roman"), LOGO, size=(860, 800))
"""
from __future__ import annotations

import base64
import os
import struct
import sys
import tkinter as tk
import zlib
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


def rgb(c: str) -> tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def mix(a: str, b: str, t: float) -> str:
    """Colour `t` of the way from a to b."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def segment(x, y, ax, ay, bx, by) -> float:
    """Distance from a point to a line segment."""
    t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
    return ((x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2) ** .5


class Line(tk.Frame):
    """A text field drawn as a ruled line to write on."""

    def __init__(self, ui: "Theme", parent, var: tk.StringVar, width: int = 20, px: int = 15,
                 weight: str = "normal", justify: str = "left") -> None:
        p = ui.p
        super().__init__(parent, bg=p["bg"])
        self.entry = tk.Entry(self, textvariable=var, width=width, justify=justify, font=ui.font(px, weight),
                              bg=p["bg"], fg=p["text"], bd=0, relief="flat", highlightthickness=0,
                              insertbackground=p["text"], insertwidth=ui.s(1.5),
                              selectbackground=p["accent"], selectforeground=p["on_accent"])
        self.entry.pack(fill="x", ipady=ui.s(2))
        rule = tk.Frame(self, height=ui.s(1.5), bg=p["line"])
        rule.pack(fill="x")
        self.entry.bind("<FocusIn>", lambda _e: rule.configure(bg=p["accent"]))
        self.entry.bind("<FocusOut>", lambda _e: rule.configure(bg=p["line"]))

    def focus_set(self) -> None:
        self.entry.focus_set()


class Button(tk.Frame):
    """A square button. The frame is its border, because Windows doesn't draw one on flat buttons."""

    def __init__(self, ui: "Theme", parent, text: str, command, main: bool) -> None:
        p, s = ui.p, ui.s
        super().__init__(parent, bg=p["text"], padx=s(1.4), pady=s(1.4))
        fill, ink = (p["text"], p["bg"]) if main else (p["bg"], p["text"])
        over, over_ink = (p["accent"], p["on_accent"]) if main else (mix(p["bg"], p["text"], .10), ink)
        self.inner = b = tk.Button(
            self, text=text, command=command, font=ui.font(17, "bold") if main else ui.font(14), cursor="hand2",
            bg=fill, fg=ink, activebackground=over, activeforeground=over_ink, disabledforeground=mix(fill, ink, .55),
            relief="flat", bd=0, highlightthickness=0, padx=s(20 if main else 11), pady=s(6 if main else 1))
        b.pack(fill="both", expand=True)
        b.bind("<Enter>", lambda _e: str(b["state"]) == "normal" and b.configure(bg=over, fg=over_ink))
        b.bind("<Leave>", lambda _e: b.configure(bg=fill, fg=ink))
        b.bind("<FocusIn>", lambda _e: tk.Frame.configure(self, bg=p["accent"]))
        b.bind("<FocusOut>", lambda _e: tk.Frame.configure(self, bg=p["text"]))

    def configure(self, **options) -> None:
        self.inner.configure(**options)

    def __getitem__(self, key: str):
        return self.inner[key]


class Theme:
    """Palette keys: bg, text, dim, line, accent, on_accent, ok, warn, err."""

    def __init__(self, root: tk.Tk, palette: dict, families: tuple, logo: dict | None = None,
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

        installed = set(tkfont.families(root))
        real = lambda n: n in installed and tkfont.Font(root, family=n, size=12).actual("family") == n
        self.family = next((n for n in families if real(n)), families[-1])

        self._logo = {n: tk.PhotoImage(master=root, data=d) for n, d in (logo or {}).items()}
        if self._logo:
            root.iconphoto(True, *[self._logo[n] for n in (128, 64, 48, 32, 16) if n in self._logo])
        root.configure(bg=palette["bg"])
        self._place_window(*size, *smallest)
        self._style()
        self._title_bar()

    # -------------------------------------------------------------- helpers
    def s(self, px: float) -> int:
        """Design pixels (at 100%) to screen pixels."""
        return max(1, round(px * self.k))

    def font(self, px: float = 15, *style: str) -> tuple:
        return (self.family, -self.s(px), " ".join(style) or "normal")

    def _place_window(self, width: int, height: int, min_width: int, min_height: int) -> None:
        r, w, h = self.root, self.s(width), self.s(height)
        left = (r.winfo_screenwidth() - w) // 2
        top = max(0, (r.winfo_screenheight() - h) // 2 - self.s(28))    # room for the taskbar
        r.geometry(f"{w}x{h}+{left}+{top}")
        r.minsize(self.s(min_width), self.s(min_height))

    def shape(self, w: float, h: float, *layers) -> tk.PhotoImage:
        """A small smooth picture on a transparent background. Each layer is (distance, colour),
        where distance(x, y) is how far a point is from the edge in pixels, negative inside."""
        w, h, rows = round(w), round(h), bytearray()
        layers = [(f, rgb(c)) for f, c in layers]
        for y in range(h):
            rows.append(0)
            for x in range(w):
                r = g = b = a = 0.0
                for far, (lr, lg, lb) in layers:
                    k = min(1.0, max(0.0, .5 - far(x + .5, y + .5)))
                    r, g, b, a = r + (lr - r) * k, g + (lg - g) * k, b + (lb - b) * k, a + (1 - a) * k
                    if k and a == k:                    # first colour here: don't mix it with black
                        r, g, b = lr, lg, lb
                rows += bytes((round(r), round(g), round(b), round(a * 255)))
        chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
        img = tk.PhotoImage(master=self.root, data=base64.b64encode(png), format="png")
        self._images.append(img)
        return img

    # ---------------------------------------------------------------- style
    def _style(self) -> None:
        p, s, bg = self.p, self.s, self.p["bg"]
        st = self.st = ttk.Style(self.root)
        st.theme_use("clam")
        for named in ("TkDefaultFont", "TkTextFont"):    # dropdown lists ignore the style's font
            tkfont.nametofont(named, self.root).configure(family=self.family, size=-s(15), weight="normal")
        flat = {"background": bg, "bordercolor": bg, "lightcolor": bg, "darkcolor": bg}
        st.configure(".", foreground=p["text"], font=self.font(), troughcolor=bg, focuscolor=p["accent"], **flat)
        st.configure("TFrame", background=bg)

        # dropdown
        st.configure("TCombobox", fieldbackground=bg, foreground=p["text"], arrowcolor=p["text"], arrowsize=s(13),
                     insertcolor=p["text"], padding=(s(6), s(2)), relief="flat",
                     **{**flat, "bordercolor": p["line"]})
        st.map("TCombobox", bordercolor=[("focus", p["accent"])], selectbackground=[("focus", p["accent"])],
               selectforeground=[("focus", p["on_accent"])])
        for k, v in (("background", bg), ("foreground", p["text"]), ("font", self.font()),
                     ("selectBackground", p["accent"]), ("selectForeground", p["on_accent"]),
                     ("borderWidth", 0), ("highlightThickness", 0)):
            self.root.option_add(f"*TCombobox*Listbox.{k}", v)

        # tick boxes and round choices, drawn with a pen
        n = s(20)
        box = lambda x, y: abs(max(abs(x - n * .45), abs(y - n * .55)) - n * .36) - s(1.5) / 2
        ring = lambda x, y: abs(((x - n * .5) ** 2 + (y - n * .5) ** 2) ** .5 - n * .38) - s(1.5) / 2
        tick = lambda x, y: min(segment(x, y, n * .22, n * .52, n * .43, n * .76),
                                segment(x, y, n * .43, n * .76, n * .95, n * .10)) - n * .075
        dot = lambda x, y: ((x - n * .5) ** 2 + (y - n * .5) ** 2) ** .5 - n * .2
        gap = tk.PhotoImage(master=self.root, width=s(7), height=1)
        self._images.append(gap)
        for kind, empty, mark in (("Checkbutton", box, tick), ("Radiobutton", ring, dot)):
            st.element_create(f"Pen.{kind}", "image", self.shape(n, n, (empty, p["text"])),
                              ("selected", self.shape(n, n, (empty, p["text"]), (mark, p["accent"]))), sticky="w")
            st.element_create(f"Pen.{kind}.gap", "image", gap, sticky="")
            st.layout(f"T{kind}", [(f"{kind}.focus", {"sticky": "nsew", "children": [
                (f"Pen.{kind}", {"side": "left", "sticky": ""}), (f"Pen.{kind}.gap", {"side": "left", "sticky": ""}),
                (f"{kind}.label", {"side": "left", "sticky": "nsew"})]})])
            st.configure(f"T{kind}", background=bg, padding=0)
            st.map(f"T{kind}", background=[("active", bg)])

        # progress bar and scrollbars
        st.configure("Horizontal.TProgressbar", thickness=s(9), troughcolor=mix(bg, p["text"], .13),
                     background=p["accent"], bordercolor=bg, lightcolor=p["accent"], darkcolor=p["accent"])
        for way, fill in (("Vertical", "ns"), ("Horizontal", "ew")):
            name, thumb = f"{way}.TScrollbar", mix(bg, p["text"], .45)
            st.layout(name, [(f"{way}.Scrollbar.trough", {"sticky": fill, "children": [
                (f"{way}.Scrollbar.thumb", {"expand": "1", "sticky": "nsew"})]})])
            st.configure(name, troughcolor=mix(bg, p["text"], .08), background=thumb, bordercolor=bg, lightcolor=thumb,
                         darkcolor=thumb, gripcount=0, arrowsize=s(9))
            st.map(name, **{k: [("disabled", bg), ("active", p["text"])] for k in ("background", "lightcolor", "darkcolor")},
                   troughcolor=[("disabled", bg)])

    # -------------------------------------------------------------- widgets
    def frame(self, parent, **pack) -> tk.Frame:
        f = tk.Frame(parent, bg=self.p["bg"])
        if pack:
            f.pack(**pack)
        return f

    def label(self, parent, text="", px: float = 15, colour: str = "text", style: str = "normal") -> tk.Label:
        """`text` is a string, or a StringVar to follow."""
        words = {"textvariable": text} if isinstance(text, tk.Variable) else {"text": text}
        return tk.Label(parent, bg=self.p["bg"], fg=self.p[colour], font=self.font(px, style), bd=0,
                        padx=0, pady=0, anchor="w", justify="left", **words)

    def line(self, parent, var: tk.StringVar, width: int = 20, px: int = 15, **more) -> Line:
        return Line(self, parent, var, width, px, **more)

    def button(self, parent, text: str, command, main: bool = False) -> "Button":
        return Button(self, parent, text, command, main)

    def log(self, parent, placeholder: str, height: int = 5) -> tk.Text:
        """Read-only text with a scrollbar that hides when it isn't needed.
        Colour tags: ok, warn, err, note."""
        p, s = self.p, self.s
        frame = self.frame(parent, fill="both", expand=True)
        text = tk.Text(frame, height=height, state="disabled", wrap="word", font=self.font(14),
                       bg=p["bg"], fg=p["text"], bd=0, highlightthickness=0, insertwidth=0,
                       selectbackground=p["accent"], selectforeground=p["on_accent"],
                       spacing3=s(3), padx=0, pady=0)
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

    def _title_bar(self) -> None:
        """Paint the title bar in the window's own colour (Windows 11)."""
        if sys.platform != "win32":
            return
        import ctypes
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            r, g, b = rgb(self.p["bg"])
            for attr, value in ((20, int(r + g + b < 380)), (35, r | g << 8 | b << 16)):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(ctypes.c_int(value)), 4)
        except (AttributeError, OSError):
            pass
