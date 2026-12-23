"""Headless smoke test: build the App, poke a few widgets/methods, destroy it."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import ps4_to_steam_gui as gui

app = gui.App()
app.update()

assert app.steam_path_var.get(), "steam path should have a default"
_ = app.user_id_combo["values"]  # just confirm this doesn't raise

# exercise validation path without a real Steam folder
app.app_id_var.set("not-a-number")
ok = app._validate_inputs()
assert ok is False, "a missing folder should fail validation"
assert app.status_var.get(), "the problem should be shown in the window"

app.app_id_var.set("268910")
app.user_id_var.set("12345678")
app.steam_path_var.set("/tmp/ps4_test/Steam")
app.source_folder_var.set("/tmp/ps4_test/source")
ok2 = app._validate_inputs()
assert ok2 is True, f"valid inputs should pass validation, got {ok2}"

app.app_id_var.set("not-a-number")
assert app._validate_inputs() is False, "non-numeric app id should fail validation"
assert "App ID" in app.status_var.get()

# previews: the pictures from the folder show up with the date from their name
end = time.time() + 10
app._scan()
while time.time() < end and len(app._previews) < min(app._file_count or 1, gui.MAX_PREVIEWS):
    app.update()
    app._drain_log_queue(reschedule=False)
    time.sleep(0.02)
assert app._file_count and app._previews, "the folder's pictures should be found and previewed"
assert any(image for image, _date, _dated in app._previews), "at least one preview should load"

app._log("hello from smoke test")
app._log_queue.put(("progress", 3, 4))
app.convert_btn.configure(state="disabled")
app._log_queue.put(("finished",))
app._drain_log_queue(reschedule=False)
app.update()
content = app.log_text.get("1.0", "end")
assert "hello from smoke test" in content, "log queue should populate the text widget"
assert app.progress["value"] == 3 and app.progress["maximum"] == 4, "progress should update via the queue"
assert str(app.convert_btn["state"]) == "normal", "finished message should re-enable the button"

app.destroy()
print("GUI SMOKE TEST PASSED")
