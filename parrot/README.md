# Personal Parrot sounds

`sam-mouth-v9-varied-e28.pkl` is the active model. To roll back, set
`model_path` in `parrot_noises.py` to `sam-hiss-v8-varied-e28.pkl`.
The recognition thresholds are unchanged.
Talon loads the model from beside `parrot_noises.py`; the checkout does not need a separate copy in
`~/.talon/parrot`. On another Mac, install a Talon build with native Parrot
support and the Talon Community fileset, then put this checkout under Talon's
`user/` directory. The trainer, its Python environment and the recordings are
not required to run the model.

In command mode, hold **shh** for up or **hiss** for down. Starting a scroll
requires 135 ms at 85% confidence for hiss or 90% for shh. Once scrolling
starts, softer recognition can sustain the same direction, and brief gaps
under 150 ms do not reset acceleration. A finger **snap** repeats the previous
Talon command. A **tut** moves the cursor to your gaze point
and focuses the window there without clicking. Spoken **eye move** remains
move-only. A tut requires a 99.9% model score.
Mouth pops are unbound in Parrot:
Parrot learns not to repeat on them, and Talon's native pop still handles zoom.
Say **parrot sounds off** to return to
built-in hiss or **parrot sounds on** to switch back. All Parrot actions are disabled during sleep.

## Checking another microphone

The model was trained on a Scarlett Solo USB. At your usual mic distance and
gain, alternate shh and hiss, then snap ten times following a harmless
command. Check that release stops scrolling, a snap repeats exactly once, and
ordinary typing and dictation do not trigger anything. The snap gate requires
both a 0.98 model score and a −23 dBFS peak in the same 30 ms frame. A quieter
input can miss real snaps even if the model identifies them correctly.

## Improving the model

Keep recordings, corrected labels, training scripts and checkpoints backed up
privately. They are not part of the runtime model. Record the specific mistakes:
keyboard keys mistaken for snaps, spoken words mistaken for shh, or softer
intentional snaps the model missed. Include more than one session and each mic
you use. Keep a separate take out of training and threshold tuning; compare
versions on missed gestures, wrong directions and false repeats per minute, not
just frame accuracy. Add one new sound at a time and recheck the existing ones.
