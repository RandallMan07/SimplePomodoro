# Settings design study

## Entry point and scope

The full timer keeps **Your rhythm**, **Have a time limit?**, and **Gentle reminders**. These cards are where you set up and run the current session. A gear in the header opens **Settings** for preferences that apply across sessions.

Start with a single settings page and a **Compact widget** group. Its first row controls aspect-ratio normalization, enabled by default. Keep the docking preview below the switch so you can see the effect before moving the real widget. The preview should use the current screen's proportions, give a text result for the chosen edge, and use the same edge calculation as an actual drop.

Use libadwaita's preferences dialog, page and group. Add named pages when settings have distinct tasks and enough rows to justify navigation. The dialog provides search when the list is long enough to need it. [Libadwaita 1.5 preferences dialog](https://gnome.pages.gitlab.gnome.org/libadwaita/doc/1.5/class.PreferencesDialog.html)

## Candidates for future groups

| Group | Candidates | When it belongs here |
| --- | --- | --- |
| **Compact widget** | Remember the dock across restarts, select a preferred monitor, choose how the summary opens. | These are repeatable desktop preferences. Remembering the dock would need a fallback when a monitor is unplugged or renamed. |
| **Sessions** | Choose what happens to a running timer when the app closes, pick a default planner rhythm, choose whether new sessions include a final break. | These affect future sessions. Keep direct edits for the current session in **Your rhythm**, and keep finish-time input in the planner. |
| **Notifications & sounds** | Configure desktop alerts by event, choose whether completion messages include quotes, and choose offline or online quotes. Link to the existing sound library if people look for it here. | The main window keeps quick reminder controls. These settings control delivery and sources across sessions. |
| **Appearance & accessibility** | Follow desktop colors or choose a theme, control timer text size, respect the desktop animation preference. | Add controls as needs arise and use desktop preferences as defaults where possible. |

The most natural addition after normalization is **Remember dock across restarts**. It addresses a known boundary of the current widget and fits beside the toggle. Notifications and appearance can stay groups on the same page until they grow into separate tasks. Give settings names that describe behavior, such as **Remember dock position**, so search can find them.

## Implementation and growth

- Use the existing atomic preferences file. Give each preference an explicit type and a default that matches current behavior. Missing or invalid values should resolve to that default. Keep session progress in the existing session store.
- Apply safe preference changes immediately and report a save failure in context. Keep the preview independent of the live timer and desktop widget. Use confirmation when a later action would discard user data.
- Keep one implementation of each preference and its underlying behavior. The full window and any future compact shortcut should open the same dialog. The compact summary already opens the full timer, so the gear can start in the full header. Add a shortcut to the expanded summary if access from compact mode proves frequent enough to justify the extra width.
- Validate a future setting at the point where it is used. For each preference, check older files, persistence after restart, and whether a change affects the current session or only the next one.
