# Features and limits

- Performance presets and editable fan curves through the Thorch backend.
- Screen brightness, audio volume, vibration and controller-plan popups.
- Screen rotation tile uses the Thorch session rotation service for automatic rotation
  and manual 0°/90°/180°/270° directions across both built-in screens.
- Matched brightness on calibrated linear Thor displays: equal logical percentages
  target equal light output, while independent sliders retain their values.
- Volume control offers System default / Software volume / Hardware volume per ALSA or Bluetooth device through WirePlumber 0.5+. Software mode bypasses coarse hardware volume steps. Selecting a mode briefly reconnects audio and retains the output, volume and mute setting. Hardware mode requests the hardware mixer when supported; unsupported hardware can still use software mixing. System default removes only Dash's override for that device. Other WirePlumber configuration is untouched.
- Movable control cards and optional monitoring cards.
- KWin window placement, task switching and screenshots.
- Window focus provides Automatic / top / bottom focus selection.
- Lock top screen makes Dash non-activating. Explicit screen locks cover the opposite bare desktop with a transparent, non-focusable touch guard below ordinary applications. Automatic removes the guard. Other applications and explicit Settings can still take focus; this does not provide independent per-screen keyboard focus.
- Dark-screen mode sets brightness to zero and exclusively inhibits that touchscreen without removing the output. The physical Dash key restores original brightness and touch. Panel scanning may continue. Client disconnection restores screens, and hardware-service restart recovers saved brightness.
- Hold a task to select CPU affinity by touch, with per-core hardware maximum frequencies and capacity-tier shortcuts.
- Task long-press menus provide maximize, minimize, windowed and checkable always-on-top actions on KWin. Window listing and controls execute directly through KWin scripting without a global-shortcut dispatch dependency. Windows whose process details are unavailable remain listed; process-specific actions are disabled when the process cannot be verified.
- Joystick lighting, configurable hardware keys and optional Android storage access.

Popup selections apply immediately. Tap outside to close. Dashboard edits are saved with the checkmark.

CPU affinity requires Apply. The initial selection follows the main thread; applying updates existing threads, not existing child processes or future launch rules. Core tiers use hardware capacity, falling back to maximum frequency when capacity is unavailable.

Only selected monitoring cards request their samplers. Missing data is shown as a dash.

AYN Thor with the Thorch BSP and KWin is the verified target. Unsupported capabilities are disabled. Gamepad focus does not isolate controller input between games. MangoHud provides frame limits and an optional in-game overlay; the dashboard does not collect FPS logs.

Android storage access is experimental and may affect Android bootability. Bypass charging and controller-layout switching have no verified backend.

The Android shared-storage view uses a kernel idmapped bind mount. The caller's
UID and primary GID are exchanged with the raw media directory's owner IDs;
other valid Linux IDs remain mapped to themselves. File ownership is not rewritten.
The view is executable, nosuid and nodev, and survives hardware-service restarts
without a userspace filesystem process. Mount, open and unmount share the same
ownership checks. Native permissions, ACLs, chmod/chown and xattr behavior apply;
the old FUSE permission rewriting is removed. This requires util-linux 2.39+ and
an idmapping-capable kernel/filesystem. Unsupported mounts report an error with
no alternate mounting backend.

Android settings also offer an on/off switch for an existing `swap.img` in the
mounted userdata root. Enabling it uses a priority above the current swap areas,
including zram; existing swapped pages stay where they are. Disabling it runs
swapoff, which can fail if memory is insufficient. Dash refuses to unmount
userdata while this swap is active. The switch reuses the Android-created file;
there is no formatting, file creation or automatic boot activation.
