# Anchored pop zoom

A single-display macOS Talon lens. Anchored zoom is the default. **Use standard zoom** switches back to the built-in lens; **use anchored zoom** switches back to this one. Talon remembers the choice across restarts. With zoom mouse enabled, pop once to open the lens and again to click. The lens is centered on the first pop. At any edge or corner, the part beyond the screen is clipped rather than shifting the lens away from your gaze. The lens places the white ring over the magnified point the mouse is hovering. The second pop clicks that same point. The system arrow stays hidden until the lens closes, even during a blink or focus change. Press **Escape** or say **cancel lens** to dismiss without clicking.

If focus follows the lens’s hover into another window, the lens stays open and waits for a fresh image before allowing a click. Switching focus elsewhere still cancels it.

Uses Talon's `tracking.zoom_width`, `tracking.zoom_height`, `tracking.zoom_scale`, and `tracking.zoom_live` settings. Selecting the lens sets the zoom gaze averaging window to 10 samples. Uses private tracker history from Talon 0.4, so recheck after Talon updates.
