"""Personal settings for Talon's built-in eye tracking."""

import sys

from talon import app


def configure_eye_tracking():
    sys.modules['talon.plugins.eye_zoom_mouse'].config.eye_avg = 10


app.register('ready', configure_eye_tracking)
