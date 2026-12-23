"""How smooth is the window? Resizes it and, on Windows, drags it by the title bar
with real mouse input, then prints how long the redraws took.

    python tests/smoothness.py
"""
import statistics
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
gui = __import__(next(ROOT.glob("*_gui.py")).stem)

LIMIT_MS = 400      # generous: the test machines are slow and have no graphics card

def resize() -> float:
    w, h, times = app.winfo_width(), app.winfo_height(), []
    for i in range(40):
        app.geometry(f"{w - (i % 10) * 6}x{h - (i % 10) * 4}")
        start = time.perf_counter()
        app.update()
        times.append((time.perf_counter() - start) * 1000)
    app.geometry(f"{w}x{h}")
    app.update()
    print(f"resize: median {statistics.median(times):.0f} ms, worst {max(times):.0f} ms per step")
    return statistics.median(times)


app = gui.App()
app.update()
print(f"font: {app.ui.sans} / {app.ui.mono}")
print("empty form,", end=" ")
resize()
if hasattr(app, "load_midi"):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from make_test_midi import make
    midi = Path(__file__).with_name("smoothness.mid")
    make(midi, bars=100)
    app.load_midi(str(midi))
    midi.unlink()
app.update()

drawn = {"Expose": 0, "Configure": 0}
for kind in drawn:
    app.bind_all(f"<{kind}>", lambda _e, k=kind: drawn.__setitem__(k, drawn[k] + 1), add="+")


def drag() -> None:
    import ctypes
    user32 = ctypes.windll.user32
    app.geometry("+20+20")
    app.lift()
    app.focus_force()
    app.update()
    for kind in drawn:
        drawn[kind] = 0
    x, y, before = app.winfo_rootx() + 260, app.winfo_rooty() - 14, app.winfo_rootx()
    ticks, done = [], []

    def tick():
        ticks.append(time.perf_counter())
        app.quit() if done else app.after(5, tick)

    def mouse():
        user32.SetCursorPos(x, y)
        time.sleep(.3)
        user32.mouse_event(2, 0, 0, 0, 0)
        for i in range(90):
            user32.SetCursorPos(x + i * 3, y + i)
            time.sleep(.012)
        user32.mouse_event(4, 0, 0, 0, 0)
        time.sleep(.3)
        done.append(True)

    threading.Thread(target=mouse, daemon=True).start()
    tick()
    app.mainloop()
    gaps = sorted((b - a) * 1000 for a, b in zip(ticks, ticks[1:]))
    print(f"drag: moved {app.winfo_rootx() - before} px, {drawn['Expose']} redraws, "
          f"{drawn['Configure']} configures, longest freeze {gaps[-1]:.0f} ms, "
          f"typical {statistics.median(gaps):.0f} ms")


print("filled in,", end=" ")
median = resize()
if sys.platform == "win32":
    drag()
app.destroy()
if "--strict" in sys.argv and median > LIMIT_MS:
    sys.exit(f"Too slow: {median:.0f} ms per step (limit {LIMIT_MS})")
