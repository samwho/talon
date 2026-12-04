# AeroSpace is a global menu-bar application, so match it when it is running
# rather than trying to match it as the focused application. These commands
# mirror the bindings in ~/.config/aerospace/aerospace.toml.
user.running: aerospace
os: mac
-

space focus left: key(cmd-ctrl-h)
space focus down: key(cmd-ctrl-j)
space focus up: key(cmd-ctrl-k)
space focus right: key(cmd-ctrl-l)

window move left: key(cmd-ctrl-shift-h)
window move down: key(cmd-ctrl-shift-j)
window move up: key(cmd-ctrl-shift-k)
window move right: key(cmd-ctrl-shift-l)

window layout tiles: key(cmd-ctrl-t)
window layout accordion: key(cmd-ctrl-m)
horizontal tiles: key(cmd-ctrl-shift-t)
vertical tiles: key(cmd-ctrl-shift-v)
horizontal accordion: key(cmd-ctrl-shift-a)
vertical accordion: key(cmd-ctrl-shift-s)
window max: key(cmd-ctrl-shift-f)
window float: key(cmd-ctrl-f)
window shrink: key(cmd-ctrl-minus)
window grow: key("cmd-ctrl-=")

# Jump directly to a named workspace.
space center: key(cmd-ctrl-1)
space left: key(cmd-ctrl-2)
space right: key(cmd-ctrl-3)
space up: key(cmd-ctrl-4)
space down: key(cmd-ctrl-5)

# Move the focused window relative to the current workspace, or send it directly to center.
space (send | move) left: key(cmd-ctrl-alt-h)
space (send | move) down: key(cmd-ctrl-alt-j)
space (send | move) up: key(cmd-ctrl-alt-k)
space (send | move) right: key(cmd-ctrl-alt-l)
space (send | move) center: key(cmd-ctrl-shift-1)

space back and forth: key(cmd-ctrl-tab)
space move monitor next: key(cmd-ctrl-shift-tab)
aero config reload: key(cmd-ctrl-r)
