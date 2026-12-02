"""Focus the window at the center of Talon's built-in pop zoom."""
import sys
import weakref

from talon import Context, actions, app, cron, noise, ui

ctx = Context()
ctx.matches = 'os: mac'
last_canvas = None


def window_key(w):
    return (w.app.pid, w.id) if w and w.app else None


def focused_window_key():
    current = window_key(ui.active_window())
    if current is not None:
        return current
    # An attached macOS sheet can own focus without appearing in Talon's
    # window list. Use its actual parent, not an arbitrary app window.
    active_app = ui.active_app()
    if active_app:
        try:
            sheet = active_app.element.get('AXFocusedWindow')
            if sheet and sheet.get('AXRole') == 'AXSheet':
                return window_key(sheet.parent.window)
        except ui.UIErr:
            pass
    return None


def focus_first_pop(retry=True):
    global last_canvas
    plugin = sys.modules.get('talon.plugins.eye_zoom_mouse')
    if plugin is None or not plugin.zoom_mouse.enabled:
        return
    zoom = plugin.zoom_mouse
    overlay = zoom.canvas
    if zoom.state != plugin.STATE_OVERLAY or overlay is None:
        # The native handler may still be setting up the overlay.
        if retry:
            cron.after('50ms', lambda: focus_first_pop(False))
        return
    if last_canvas is not None and last_canvas() is overlay:
        return
    last_canvas = weakref.ref(overlay)
    x, y = zoom.gaze.x, zoom.gaze.y
    # Ignore the menu bar and Dock, where off-workspace windows can peek in.
    if not any(
        r.x <= x < r.x + r.width and r.y <= y < r.y + r.height
        for r in (s.visible_rect for s in ui.screens())
    ):
        return
    try:
        w = ui.window_at(x, y)
        target = window_key(w)
        if target is not None and target != focused_window_key():
            w.focus()
    except ui.UIErr:
        pass  # Leave Talon's lens alone if there is no focusable window.


def on_pop(_state):
    plugin = sys.modules.get('talon.plugins.eye_zoom_mouse')
    if plugin is not None and plugin.zoom_mouse.enabled:
        # Native zoom accepts either pop payload. Only act on a new overlay,
        # which may appear after our noise callback runs.
        cron.after('16ms', focus_first_pop)


@ctx.action_class('tracking')
class Tracking:
    def zoom():
        actions.next()
        focus_first_pop()


if app.platform == 'mac':
    noise.register('pop', on_pop)
