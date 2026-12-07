# Review plan for the next SimplePomodoro release

The review branches start from release 0.1.1 at `8d4cbec`. Each feature can be reviewed and approved independently.

| Branch | Commit | Review scope | Status |
| --- | --- | --- | --- |
| `hotfix-movable-dropdown` | `b375465` | Dock the compact arrow and choose how edge distance is calculated. | Settings follow-up in review |
| `hotfix-finish-time` | `8b15567` | Use a local finish time in Find my rhythm. | In review |
| `hotfix-completion-quote` | `b2d8343` | Add a random quote to the session completion notification. | Pending |

## Movable compact widget

The usable monitor area is the reference for docking. It includes the space below the desktop panel and above any reserved dock. When the drag ends, compare the gaps from the arrow to each edge as if the usable area were square. Divide the left and right gaps by the usable width, and the top and bottom gaps by the usable height. The smallest fraction determines where the arrow attaches and the direction in which the timer summary opens. Keep the along-edge position and give the summary room to open near corners.

Keep the original tab footprint on the top and bottom at 46 × 24 logical pixels. Rotate it to 24 × 46 on the left and right so the span along the edge and depth into the screen match. Hide the hover summary on pointer press and keep it hidden while dragging. Retain the starting top-center location, keyboard controls, hover fade, click-to-pin, and minimize-back interaction. Keep the chosen location when switching between compact and full modes in the same application session. The compact widget continues to use the desktop's Wayland layer-shell support and shares the full window's timer.

### Settings follow-up

The previous dropdown review approved commit `5b0a208`. The Settings gear in the full window now opens a native dialog. **Normalize snap distance** is on by default and stores the choice across restarts. Turning it off compares the gaps in logical pixels.

In **Snap preview**, move the test point with the pointer or arrow keys. The dotted line and highlighted edge show where that drop would land. The diagram uses the current monitor's proportions. The real widget still docks within the usable area inside reserved desktop panels.

Try toggling the switch with the preview point in its initial position. On a landscape monitor it demonstrates the difference between the two modes. Close Settings, enter compact mode, and try the same drop on the real screen. [Normalization on](screenshots/settings-normalized.png) · [Normalization off](screenshots/settings-pixel-distance.png) · [Settings design study](settings-design.md)

## Finish-time planning

Keep the existing minutes input and add a local 24-hour finish time. A clock time earlier than the current clock time means the following day. Work in whole elapsed minutes so the suggested focus and rest rounds fit the time available at the moment of planning. Reuse the current planner's rhythm preferences, rounds and final break. Show the planned finish if started now and the spare time. Start, pause and reset remain under the user's control.

## Completion quote

Add a short, randomly selected quote to the existing session completion notification. Fetch a quote in the background so completion and the chime stay immediate. Use a bundled line when the service is unreachable or a quote is unavailable. Attribute online quotes and link to their source. A session that finished while the app was closed continues to restore silently.

The historical Quote of the Day protocol is RFC 865. The feature uses the ZenQuotes HTTPS API for random selection and encrypted transport.

- [Quote of the Day Protocol](https://www.rfc-editor.org/info/rfc865/)
- [ZenQuotes API documentation](https://docs.zenquotes.io/zenquotes-documentation/)

## Try each feature

Run `./run.sh` from the feature's sibling worktree under `../SimplePomodoro-worktrees`. Close any other running SimplePomodoro instance before launching a branch. All versions share the application ID. The regular XDG preferences and saved session are used unless you set temporary XDG locations.

1. For docking, click the compact control in the title bar. Hover to show the timer, then press and hold the arrow. The timer should disappear before you move the pointer. Drag near each edge and release. The arrow should attach to the nearest edge on the normalized square and keep the same proportions when it rotates. On a landscape display, try releasing a quarter of the way from the left and one-third of the way down. The arrow should snap left. Move off and back to the arrow to reveal the timer toward the inside of the screen. Click to pin the summary and use its minimize control to bring the arrow back. Open the full timer, enter compact mode again, and check that the edge and position carry over. Dragging stays on the monitor where compact mode was opened. A fresh launch starts at top center. [Top-edge screenshot](screenshots/movable-dropdown-top.png) · [Left-edge screenshot](screenshots/movable-dropdown.png)
2. For finish time, select **Finish time** under **Have a time limit?**, enter a future time such as `21:00`, and click **Find my rhythm**. Compare the applied focus, rest and round values with the estimated finish and spare time. Try an earlier time to check the tomorrow label and `24:00` to check invalid input. Switch back to **Available minutes** to verify its value. The estimate assumes a start at planning time and an uninterrupted session. [Finish-time planner screenshot](screenshots/finish-time-planner.png)
3. For quotes, set **Focus** and **Rest** to one minute and **Rounds** to one. Start the session and let the final break end. Check that the **Session complete** desktop notification contains a quote. If the quote came from ZenQuotes, the author and source are included. Run another short session with the network disconnected to see a bundled line. Display and action support depend on the desktop notification daemon. [Online quote preview with test data](screenshots/completion-quote.png) · [Offline quote preview](screenshots/completion-quote-offline.png)

## Verification

| Feature | Unit tests | Graphical checks |
| --- | --- | --- |
| Docking and settings | 82 passed | GTK smoke passed on isolated Hyprland and Sway. Real pointer checks on Hyprland covered all four edges, the original and rotated allocations, alignment below a reserved panel, inward summary placement, click-to-pin, position reuse, and pointer input to the window underneath. Screen captures verified the summary clears on press and stays clear while the pointer is held or moving. Unit tests cover 16:9, ultrawide and portrait edge selection. Real Hyprland drags verified left and right selection from points that previously snapped to the top. Real pointer checks opened the gear dialog, changed the preview point, and confirmed the selected mode affects docking and survives restarting the app. |
| Finish time | 80 passed | GTK smoke passed on isolated Hyprland and Sway. Tests cover partial minutes, overnight planning, DST gaps and repeated clock times, and returning to the minutes input. |
| Completion quotes | 78 passed | GTK smoke passed on isolated Hyprland and Sway. Mako received the fallback and a simulated online response through the actual notification path. Invoking its source action dispatched the ZenQuotes link. |

GTK logged an occasional frame-timing warning while remapping the arrow. The pointer and GTK checks completed successfully.

ZenQuotes returned a parseable live response during testing and timed out on subsequent attempts. The notification check for online content used a fixed test response.

Run the unit suite from any worktree with `PYTHONPATH=src /usr/bin/python -m unittest discover -s tests -v`. Run GUI checks with `PYTHONPATH=src /usr/bin/python tests/gtk_smoke.py` from a Wayland graphical session with layer-shell support and gtk4-layer-shell installed.

## Release gate

Review each feature in its persistent sibling worktree before integration. After all selected features are approved, integrate the approved branches, verify the combined application and package, and update the release metadata and changelog. Upload and create a new annotated version tag in the agreed release sequence.
