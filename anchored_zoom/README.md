# Anchored pop zoom

A single-display macOS Talon lens. Say **use anchored zoom** to select it for the current session. With zoom mouse enabled, pop once to open the lens and again to click. The lens stays on screen, but the original gaze point stays under your eyes, even at a corner. The ring tracks the underlying hover and click target; the system arrow is hidden while aiming. Press **Escape** or say **cancel lens** to dismiss without clicking. Say **use standard zoom** to switch back.

Uses Talon's `tracking.zoom_width`, `tracking.zoom_height`, `tracking.zoom_scale`, and `tracking.zoom_live` settings. Selecting the lens sets the zoom gaze averaging window to 10 samples. Uses private tracker history from Talon 0.4, so recheck after Talon updates.
