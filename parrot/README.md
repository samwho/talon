# Personal Parrot sounds

`sam-clean-v5-final-varied-e14.pkl` is the active model; `sam-pilot-v3.pkl` is kept for rollback. Talon loads the model from beside
`parrot_noises.py`; the checkout does not need a separate copy in
`~/.talon/parrot`. On another Mac, install a Talon build with native Parrot
support and the Talon Community fileset, then put this checkout under Talon's
`user/` directory. The trainer, its Python environment and the recordings are
not required to run the model.

In command mode, hold **shh** for up or **hiss** for down. A finger **snap**
repeats the previous Talon command. A **tut** moves the cursor to your gaze point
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
