os: mac
tag: user.samwho_parrot
mode: command
and not mode: user.samwho_drag
and not mode: user.samwho_screenshot
and not mode: user.samwho_whisper
-
parrot(shh): user.samwho_parrot_scroll("UP")
parrot(shh:repeat): user.samwho_parrot_scroll("UP")
parrot(shh:stop): user.samwho_parrot_release("UP")

parrot(hiss): user.samwho_parrot_scroll("DOWN")
parrot(hiss:repeat): user.samwho_parrot_scroll("DOWN")
parrot(hiss:stop): user.samwho_parrot_release("DOWN")

parrot(snap): user.samwho_parrot_repeat()
parrot(tut): user.samwho_parrot_eye_move()
