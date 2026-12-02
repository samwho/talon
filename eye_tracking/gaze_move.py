"""Fallback for eye move when gaze OCR isn't receiving Talon's Tobii frames."""
import sys
import time

from talon import Context, Module, actions, ctrl, ui

mod = Module()
ctx = Context()
ctx.matches = 'os: mac'


def native_gaze_point():
    plugin = sys.modules.get('talon.plugins.eye_mouse_2')
    history = getattr(getattr(plugin, 'always_on', None), 'history', None)
    frame = history[-1] if history else None
    if not frame or not 0 <= time.perf_counter() - frame.ts <= 0.1:
        return None
    if not any(eye is not None and eye.validity == 0 for eye in (frame.left, frame.right)):
        return None
    gaze = frame.gaze
    if gaze is None or not (0 <= gaze.x <= 1 and 0 <= gaze.y <= 1):
        return None
    screens = ui.screens()
    if len(screens) != 1:
        return None  # Don't guess which display is calibrated.
    r = screens[0].rect
    return (r.x + min(round(gaze.x * r.width), r.width - 1),
            r.y + min(round(gaze.y * r.height), r.height - 1))


def ocr_tracker():
    ocr = sys.modules.get('user.talon-gaze-ocr.gaze_ocr_talon')
    return getattr(ocr, 'tracker', None)


@mod.action_class
class Actions:
    def samwho_move_and_focus_at_gaze():
        """Move the pointer and focus its destination window without clicking."""
        tracker = ocr_tracker()
        if tracker is None or not tracker.is_connected:
            return
        point = tracker.get_gaze_point() or native_gaze_point()
        if point is None:
            return  # No fresh gaze: don't focus the window under the old pointer.
        x, y = map(round, point)
        ctrl.mouse_move(x, y)
        if any(s.visible_rect.contains(x, y) for s in ui.screens()):
            actions.user.focus_at(x, y)


@ctx.action_class('user')
class GazeMove:
    def move_cursor_to_gaze_point(offset_right: int = 0, offset_down: int = 0):
        tracker = ocr_tracker()
        # Preserve OCR's own behavior if it has data or was explicitly disconnected.
        if tracker is not None and tracker.is_connected and not tracker.has_gaze_point():
            point = native_gaze_point()
            if point is not None:
                actions.mouse_move(point[0] + offset_right, point[1] + offset_down)
                return
        actions.next(offset_right, offset_down)
