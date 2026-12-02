# Eye tracking

With Talon's built-in **zoom mouse** enabled on macOS, the first pop opens the lens and focuses the window at its center without clicking. If that window is already focused, the first pop only opens the lens. The second pop uses Talon's built-in click behavior. AeroSpace’s focus-follows-mouse is not needed.

## Optional extra calibration

**Run extra calibration** uses Talon’s native calibration UI and the Tobii 5’s on-device fitter with 14 dots: five in the menu bar, five across the interior, and four along the bottom edge. In a 25-dot trial the tracker saved only the last 14 submitted dots. Follow the native UI; Escape or **cancel extra calibration** stops the run. If a fit completes, it can affect all Talon gaze features. The tool reads the tracker back to check the recorded targets and whether Talon saved the same profile. It does not measure accuracy automatically.

Before starting, the matching tracker and Talon profile is backed up as `before.bin` in a timestamped folder under `~/Library/Application Support/TalonExtraCalibration/on-device/`. To roll back, quit Talon, restore that file as `~/.talon/calib.bin`, then reconnect the tracker and start Talon. Read the tracker back to confirm it loaded the backup.
