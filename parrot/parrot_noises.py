"""Use Sam's local Parrot model; leave built-in hiss as the fallback."""

import sys
import time
from pathlib import Path

from talon import Context, Module, actions, cron, scope, settings
from talon.experimental.parrot import ParrotDelegate, ParrotSystem
from talon.scripting import rctx

mod = Module()
mod.tag("samwho_parrot", desc="Use the personal Parrot noise model")
enabled = Context()
# Keep the user's on/off preference, but never expose the Parrot tag in sleep,
# even if another script has also enabled command mode.
enabled.matches = "not mode: sleep"
replace_hiss = Context()
replace_hiss.matches = """
os: mac
mode: command
tag: user.samwho_parrot
"""


# A snap must reach -23 dBFS peak in the same 30 ms window as the prediction.
SNAP_MIN_PEAK = 10 ** (-23 / 20)

_SCROLL_START_SCORE = {"hiss": 0.85, "shh": 0.90}
_SCROLL_SUSTAIN_SCORE = 0.75
_SCROLL_START_TIME = 0.135
_SCROLL_RELEASE_GRACE = 0.150


class SnapFilteredSystem(ParrotSystem):
    retired = False

    def retire(self):
        _stop_scroll()
        # Unloading the grammar doesn't close Parrot's native audio stream.
        with self.lock:
            self.retired = True
            stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()

    def on_frame(self, ts, audio_frame):
        if self.retired:
            return
        # ParrotFrame.power is RMS, not peak. Capture the actual waveform peak
        # before the native classifier synchronously calls pattern_match.
        self.delegate.snap_loud = "snap" in self.mapped and (
            audio_frame.max() >= SNAP_MIN_PEAK or audio_frame.min() <= -SNAP_MIN_PEAK
        )
        return super().on_frame(ts, audio_frame)


class Sounds(ParrotDelegate):
    def __init__(self):
        self.snap_loud = False
        self.last_frame = self.last_snap = self.last_tut = float("-inf")
        self.pending = self.held = None
        self.since = self.last_hold = 0.0

    def set_class_names(self, classes):
        if not {"shh", "hiss", "snap"}.issubset(classes):
            raise ValueError(f"Missing expected Parrot sounds in {classes}")

    def power_threshold(self, power):
        # As in the pilot, score quiet frames too, so release isn't lost.
        return system is not None and bool(system.mapped)

    def pattern_match(self, frame):
        now = frame.ts
        gap = now - self.last_frame
        if not 0 <= gap < 0.1:
            # Never count missing frames toward starting a new hold.
            self.pending = None
            self.last_snap = self.last_tut = float("-inf")
        if gap < 0 or now - self.last_hold >= _SCROLL_RELEASE_GRACE:
            self.held = None
        self.last_frame = now
        winner = max(frame.classes, key=frame.classes.get)
        prob = frame.classes[winner]

        # Starting or changing direction needs sustained, strong evidence. An
        # established hold can survive softer frames and short recognition dips.
        candidate = (
            winner if winner in _SCROLL_START_SCORE and prob >= _SCROLL_START_SCORE[winner] else None
        )
        if candidate != self.pending:
            self.pending, self.since = candidate, now
        if candidate and now - self.since >= _SCROLL_START_TIME:
            self.held = candidate
        if self.held == winner and prob >= _SCROLL_SUSTAIN_SCORE:
            self.last_hold = now

        active = {self.held} if self.held else set()
        if winner == "snap" and prob >= 0.98 and self.snap_loud:
            if not self.held and now - self.last_snap >= 0.2:
                active.add("snap")
            self.last_snap = now
        if winner == "tut" and prob >= 0.999:
            if not self.held and now - self.last_tut >= 0.2:
                active.add("tut")
            self.last_tut = now
        return active


# Recognition pulses renew the hold; only the fixed-rate timer moves the page.
_SCROLL_TIMEOUT = 0.25  # Stop even if a disconnected mic never sends :stop.
_state = None
_scroll_job = None
_last_pulse = 0.0


def _stop_scroll():
    global _state, _scroll_job
    _state = None
    if _scroll_job is not None:
        cron.cancel(_scroll_job)
        _scroll_job = None


def _scroll_allowed():
    return _can_act() and settings.get("user.mouse_enable_hiss_scroll")


def _scroll_tick():
    if _state is None or time.monotonic() - _last_pulse >= _SCROLL_TIMEOUT or not _scroll_allowed():
        _stop_scroll()
        return
    _state.scroll_continuous_helper()


def _can_act():
    modes = scope.get("mode")
    return (
        actions.speech.enabled()
        and "sleep" not in modes
        and "command" in modes
        and "user.samwho_parrot" in scope.get("tag")
    )


@mod.action_class
class Actions:
    def samwho_parrot_repeat():
        """Repeat once only if Parrot is still enabled when the snap runs."""
        if _can_act():
            actions.core.repeat_command(1)

    def samwho_parrot_eye_move():
        """Move to the gaze point and focus that window on a tut."""
        if _can_act():
            actions.user.samwho_move_and_focus_at_gaze()

    def samwho_parrot_scroll(direction: str):
        """Start or renew a hold without making the scroll cadence depend on audio."""
        global _state, _last_pulse, _scroll_job
        if not _scroll_allowed():
            _stop_scroll()
            return
        mouse = sys.modules["user.community.plugin.mouse.mouse_scroll"]
        now = time.monotonic()
        target = mouse.ScrollingDirection[direction]
        fresh = now - _last_pulse < _SCROLL_TIMEOUT
        _last_pulse = now
        if _state is not None and _state.scroller.direction == target and fresh:
            return
        _stop_scroll()
        if mouse.ctx.tags:
            actions.user.mouse_scroll_stop()
        _state = mouse.ScrollingState()
        _state.scroller.set_direction(target)
        _state.reset_scrolling_start_time()
        _state.scroll_continuous_helper()
        _scroll_job = cron.interval("16ms", _scroll_tick)

    def samwho_parrot_release(direction: str):
        """Reset acceleration when the current noise ends."""
        if _state and _state.scroller.direction.name == direction:
            _stop_scroll()

    def samwho_parrot_enable(on: bool):
        """Switch between Parrot sounds and the original built-in hiss."""
        _stop_scroll()
        enabled.tags = ["user.samwho_parrot"] if on and system is not None else []


@replace_hiss.action_class("user")
class BuiltinHiss:
    def noise_trigger_hiss(active: bool):
        # Ignore both edges: the native hiss release must not cancel Parrot.
        pass


model_path = Path(__file__).with_name("sam-mouth-v9-varied-e28.pkl")
system = None
if model_path.is_file():
    system = SnapFilteredSystem(str(model_path), Sounds())
    rctx.register(free_eval="self.retire()", self=system)
    enabled.tags = ["user.samwho_parrot"]
