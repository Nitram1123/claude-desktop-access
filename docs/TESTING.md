# Beta validation

See the installation steps, feature-status table and complete beta checklist in [readme.md](../readme.md).

Record each scenario as Pass, Fail, Not available, or Not tested. Version 2026.2.1 has been used with Claude and NVDA 2026.2. A reviewed log showed false Read aloud activity, stuck busy state and repeated history confirmation. Version 2026.2.2 adds regression coverage and fixes; live post-update verification is pending.

Automated scope: inherited output/state/parsing/privacy behavior; synthetic Claude message fields and selected tabs; process isolation; prompt guards; archive integrity and reproducibility. Synthetic fields are deliberately labeled as synthetic, not captured from Claude.

Release acceptance after beta feedback: verify free-account chat on stable NVDA 2026.2, typing and Braille protection, no cross-application interception, canceled/failed requests, app restart, and reported supported paid workflows. Keep unsupported features clearly identified.

## Unreleased changes

- In a temporary profile, open Input Gestures from Claude. Check the default shortcuts and assign each of the 14 other commands in turn. Verify NVDA+Alt+H assigned to chat history. Reload NVDA, test an older profile with global bindings and check that the add-on leaves personal gestures unchanged.
- In Notepad and in a browser on claude.ai, verify that the commands disappear from Input Gestures and ordinary key behavior is preserved. Repeat after minimizing and closing Claude. Switch to a different Claude window between the key and its action. Check for unexpected speech, focus, clipboard or configuration changes.
- On French Canadian, French and US keyboards, test navigation with the grave accent. If it is a dead key, check NVDA+Alt+N with NVDA+1 before assigning it. Check desktop and laptop layouts.
- If an embedded page is available, put focus in it and reload. Check that the start and end announcements follow that page. Keep a second page idle while the first is loading, pause announcements, switch windows and leave the page. A different page or an elapsed delay must never trigger completion.

## 2026.2.2 retest

- Finish a chat response with Read aloud visible: no false Reading finished announcement.
- Finish a response after a tool reports completion: working feedback stops after a quiet interval.
- Allow generation to pause and resume: no premature completion using the old quiet interval.
- Leave recent history unchanged: no repeated confirmation loop. Add or rename a chat and verify the changed list refreshes after confirmation.
- A sidebar title or ordinary link beginning with Reading or Running must not produce activity feedback.
