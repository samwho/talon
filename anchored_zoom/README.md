# Anchored pop zoom

A single-display macOS Talon lens. Anchored zoom is the default. **Use standard zoom** switches back to the built-in lens; **use anchored zoom** switches back to this one. Talon remembers the choice across restarts. With zoom mouse enabled, pop once to open the lens and again to click. The lens is centered on the first pop. At any edge or corner, the part beyond the screen is clipped rather than shifting the lens away from your gaze. The lens places the white ring over the magnified point the mouse is hovering. The second pop clicks that same point. The system arrow stays hidden until the lens closes, even during a blink or focus change. Press **Escape** or say **cancel lens** to dismiss without clicking.

The first pop focuses the window under the center of the lens without clicking. If that window is already focused, the first pop only opens the lens. The lens waits for focus to change and for a fresh image before it can click. Moving your gaze within the lens does not refocus windows. If the focus request fails or you switch focus elsewhere, the lens cancels without clicking. AeroSpace’s focus-follows-mouse is not needed.

## Optional extra calibration

**Run extra calibration** uses Talon’s native calibration UI and the Tobii 5’s on-device fitter with 14 dots: five in the menu bar, five across the interior, and four along the bottom edge. In a 25-dot trial the tracker saved only the last 14 submitted dots. Follow the native UI; Escape or **cancel extra calibration** stops the run. If a fit completes, it can affect all Talon gaze features. The tool reads the tracker back to check the recorded targets and whether Talon saved the same profile. It does not measure accuracy automatically.

Before starting, the matching tracker and Talon profile is backed up as `before.bin` in a timestamped folder under `~/Library/Application Support/TalonExtraCalibration/on-device/`. To roll back, quit Talon, restore that file as `~/.talon/calib.bin`, then reconnect the tracker and start Talon. Read the tracker back to confirm it loaded the backup.

Uses Talon's `tracking.zoom_width`, `tracking.zoom_height`, `tracking.zoom_scale`, and `tracking.zoom_live` settings. Selecting the lens sets the zoom gaze averaging window to 10 samples. Uses private tracker history from Talon 0.4, so recheck after Talon updates.
