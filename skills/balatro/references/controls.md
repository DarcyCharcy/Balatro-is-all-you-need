# Desktop control

Use a current host-provided, app-scoped view of the game. Read the host's control documentation, use its supported APIs and respect the player's pointer preference. The Mac helper below is optional for environments where native control is expressly permitted. No setup is required for screenshot coaching.

## Observe, act, observe

1. Bind the game window, never a browser tab containing a guide or an unrelated app. Read the full image, including the title bar and edge of the rightmost card. Identify the screen before choosing any controls.
2. In a live hand, number physical cards from **1 on the left**. Use the exposed upper-middle portion of each card, away from overlapping borders. Raised cards shift vertically. Never reuse a point after a draw, sort, resize or change of hand size.
3. For a new input setup, test one reversible selection, check the raised card, then deselect it and check again. Respect forced selections. Stop sending events if an unrequested card moves.
4. To reorder, start on the card body, hold for roughly 0.2 seconds, move horizontally through intermediate points into the desired slot, pause, and release. Use the host's drag gesture when available. Do not drag through Play, Discard, Sell, or Use. The last selected card can be left of unselected cards.
5. Inspect the new hand. A click toggles selection. It does not establish a new order. If dragging failed, re-locate the card and retry once with a corrected grip. A visible rank/suit sort is a fallback only when it yields the required order. Re-read the entire hand afterwards. Never take the user's physical mouse to force a drag.
6. Read the **actual** raised cards and preview on a fresh frame. Match the full selection, including unscored kickers. Discard only after the same identity check. Verify each changed state before sending a consequential action. After animation, a missing button or a re-dealt hand usually means the input already landed.
7. In shops, read price and affordability from the current frame. Confirm the highlighted object by name before clicking its separate purchase, use or sale control. Another item can shift into the same spot immediately. For packs, verify how many picks remain and what each pick changes.

## Check a fragile selection

Transcribe the two lists independently. Use stable, unique labels such as `Qs-glass-1`. Follow actual left-to-right order. After movement do not label a different physical card with the original position number. Use the same hand label for the intended and observed types.

```sh
python3 scripts/verify.py --plan J 6 3 Tr Qg --raised J 6 3 Tr Qg \
  --expected flush --preview flush --points 15078 --need 14876
```

Exit 0 means the supplied observations match. Exit 3 flags a changed selection, order, preview or insufficient points. Exit 2 indicates invalid arguments. Omit both score flags for discards or a deliberately partial scoring hand. This script compares transcriptions. It cannot see the screen or send events.

## Optional macOS adapter

Use this only with an explicit request for Mac control and a host that permits it. It is experimental, restricted to the Apple Arcade app `com.playstack.balatroarcade` and a single visible window titled Balatro or Balatro+. Other builds require host-provided controls. The source uses AppKit and Core Graphics. Swift from Apple Command Line Tools is required. The helper checks existing Screen Recording and Accessibility rights. It does not grant them or open permission prompts on purpose.

Run these in the **skill directory**. The self-test only uses synthetic rectangles.

```sh
swift scripts/mac.swift self-test
swift scripts/mac.swift capture
```

Capture prints a fresh frame identifier, pixel dimensions and a private temporary PNG path. Inspect that actual PNG with an image viewer tool. Use full-image pixels, including the title bar. When a viewer downsizes an image, multiply each coordinate by original dimension divided by displayed dimension on that axis. Never reuse the sample hand from the calculator as live coordinates.

- `swift scripts/mac.swift click FRAME X Y` prints a plan.
- `swift scripts/mac.swift drag FRAME X Y END_X END_Y` prints a drag plan.
- Append `--send` to a verified plan to send **one** targeted gesture. Only use a token from the latest inspected frame. No automatic click follows a drag.
- Capture again after the action. Frames expire after 90 seconds. Window geometry, process, token and bounds are checked. A frame cannot detect every animation or player intervention within an unchanged window.
- A capture replaces the previous temporary image. Run `swift scripts/mac.swift clear` at the end of a session to remove the frame and its metadata.

The adapter posts to the game's process only. It has no global mouse fallback. Some builds ignore background events or require foreground tracking for drags. A successful exit confirms dispatch only. If the image does not show the expected result, use the host's app-specific controls or give the player the verified move in coaching mode.
