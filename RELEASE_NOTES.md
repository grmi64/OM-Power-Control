## OM Power Control 0.1.42 for macOS (build 80)

- Added optional automatic CAT recovery for OM2501A, OM3501A and OM4001A amplifiers with a compatible radio on the local network. The setting defaults to off and remembers your choice.
- Recovery requires an active CAT profile, five seconds of stable disagreement of at least 1 kHz, the radio receiving and the amplifier idle in Off or Standby. It skips disabled CAT and checks the restored profile and frequency.
- See Settings and connection history for results. If recovery is unconfirmed, verify the amplifier and antenna before transmitting.
- The reset sequence was verified on OM3501A firmware 3.42. OM2501A and OM4001A coverage is simulated.

## OM Power Control 0.1.41 for macOS (build 77)

- Added Previous antenna and Next antenna controls for OM-3501A firmware 3.42. The selector shows the confirmed antenna and disables directions without an eligible port on the current band.
- Antenna changes require fresh amplifier data and RF off. Each change is checked against amplifier readback.
- Compatible DX Caliber DEV builds can use the same controls through local OM Power Control sharing.

## OM Power Control 0.1.40 for macOS (build 74)

- With OM3501A high power off, brief telemetry gaps keep the amplifier status, antenna name, slow readings, and Power on button visually steady.
- During an Off-state band change, frequency and antenna update together when both replies arrive. If the frequency arrives alone, the app shows the new frequency with a dash for the antenna after a short wait.
- RF readings and operating controls still expire after three seconds of stale telemetry. The connection badge shows Stale after five seconds.

Apple silicon Macs running macOS 14 or later.

## OM Power Control 0.1.39 for macOS (build 68)

- Adds German, French, and Slovak in **Settings → Appearance → Language**.
- Language changes take effect immediately and are saved across restarts. System default follows your language preferences and falls back to English.
- The main display, settings, tuning screens, and common warnings are translated. Some diagnostic and manufacturer messages can still appear in English.

Apple silicon Macs running macOS 14 or later.

## OM Power Control 0.1.38 for macOS (build 67)

- OM3501A automatically retries for up to three minutes after a qualifying idle telemetry timeout. This restores monitoring after exiting the amplifier’s front-panel LAN Setup screen.
- Reconnection restores telemetry without replaying operating commands. The RF freshness cutoff and command confirmation checks remain in effect.
- Verified on an OM3501A running firmware 3.42 by opening and exiting LAN Setup and observing automatic recovery in Operate.

Apple silicon Macs running macOS 14 or later.

## OM Power Control 0.1.37 for macOS (build 65)

- The OM3501A connection badge waits five seconds for telemetry before showing Stale. RF readings and operating controls still use the three-second freshness cutoff.
- Slow OM3501A readings, including frequency and antenna name, remain visible through brief gaps.
- Normal transmission shows the Transmitting status without a repeated footer warning. Amplifier faults and command errors remain visible.

Apple silicon Macs running macOS 14 or later.

## OM Power Control 0.1.36 for macOS (build 62)

- Adds manual Tune and Load adjustments with position readback, frequency, SWR and power. Manual tuning was operator-tested on an OM3501A with firmware 3.42.
- Manual tuning and supported automatic tuning use the amplifier’s admin password. Tune windows distinguish Hide from a confirmed Exit. The operator controls RF and drive.
- Adds separate Auto Tune and Manual Tune notices, with an independent “Don’t show again” choice.
- Keeps slow OM3501A readings visible through brief gaps, aligns the screen-current zero mark, and shows the saved callsign below Stay on top.

Apple silicon Macs running macOS 14 or later. The installer uses the regular OM Power Control app identity and settings. Windows distribution is deferred.

### Development build history

Build 61 closes the Manual Tune window after the amplifier confirms Save and exit or Exit without saving.

Build 60 hides Show Auto Tune window once the amplifier confirms Exit. Hiding an active window still lets it be reopened.

Build 59 uses the green theme colors for the callsign badge and Operate banner. Forward wattage stays amber.

Build 58 moves the callsign badge below Stay on top and keeps it synchronized with saved settings.

Build 57 keeps OM-3501A slow telemetry visible across brief gaps and centers the screen-current zero mark above its label.

Build 56 labels the Manual Tune window button Close before tuning and Hide during an active session. The reopen labels are Show Auto Tune window and Show Manual Tune window.

Build 55 adds separate Auto Tune and Manual Tune notices with an independent, saved “Don’t show again” choice for each. Build 55 uses the display name OM Power Manual Tune.

Build 54 removes the older-firmware OM3501A test override. Manual and automatic tuning use the amplifier admin password, with the existing option to remember an accepted password.

Build 53: Manual tune… is disabled outside Operate, including Standby, and becomes available again in Operate. An already-open manual window retains its existing state and guarded controls.

Build 52: live refresh avoids redundant text-node replacement, preserving selection of unchanged labels and messages. Auto-tune detail is composed before one text update. Live values, bar graphs and warnings continue updating normally.

Build 51: native web controls accept the first activating mouse click, so opening Manual tune does not require a separate click just to focus the window. The OM3501A older-firmware test bypass remains available.

Build 50: isolated OM3501A older-firmware test bypass starts ON for manual/automatic tuning, with a visible session switch to restore password unlock. Actual INFO identity is required; other models and normal builds remain password protected.

Build 49: OM3501A automatic tuning now requires the same P/ACK/password/POK unlock and Remember-on-acceptance flow as manual tuning. A rejected typed password does not overwrite a working saved password.

OM Power Control 0.1.36 manual-tuning development test (build 47)

- Adds a manual-tuning window for reported OM3501A, OM2501A and OM4001A firmware 3.16+. Opening/hiding it sends no commands. Entry uses the admin password handshake, then M/MAN and a read of current Tune/Load positions.
- Single-step Tune/Load adjustments send one <, >, - or + and wait for the matching returned position; no press-and-hold or retry. Manual/automatic tuning and other operating commands are mutually exclusive.
- Save and exit requires SAVE; Exit without saving requires ESC. RF must be off for entry, Save and Exit. Adjustments require confirmed manual mode, fresh positions and fresh RF measurements while transmitting. Fault/unknown model/countdown/freshness/uncertain-result guards remain.
- Frequency, SWR and output power for all three models. Iscreen appears in manual and automatic tuning windows for OM3501A and OM2501A; OM4001A omits it.
- OM2501A basic operating controls and automatic tuning remain monitoring-only pending validation; manual tuning is a separate development capability. Select Operate on the amplifier itself if app basic controls are unavailable.

Development limits: protocol/simulation implementation, not hardware qualification. See MANUAL-TUNING.md. Actual movement per click and preservation of previously auto-tuned positions on M entry require operator verification. The simulated step and discard behavior are fixtures, not manufacturer guarantees. No automated hardware/RF operations performed.

OM Power Control 0.1.35 prerelease 4 (build 46)

Build 46: tuning window now shows frequency in the header and numeric SWR using the main meter’s green/brown/red scale. Removes the band label. Adds the Screen Current (Iscreen) meter between Load Position and Output Power for OM3501A only; other reported models omit it. Stale/disconnected readings remain unavailable.

- Integrates PR #11: redesigned full/compact views, prominent SWR and fixed reflected/input meters, auxiliary fan controls, selectable colour themes and an OM2501A monitoring-only profile.
- Enables OM4001A operating controls and password-unlocked automatic tuning based on operator-reported firmware 3.42 testing. Unknown models remain monitoring only; warm-up/cooling, transmission, fault, freshness and command-confirmation guards remain enforced.
- Remembers a typed admin password only after the amplifier accepts it. A rejected typed password does not replace/delete a working saved password. Saved passwords use a private, unencrypted local file; Settings offers Forget. Passwords are excluded from snapshots and redacted in traces.
- Adds a dedicated automatic-tuning window with Tune/Load positions, tuning offset, power/input feedback and current-tune RF-stop alerts. Confirmed RF-off settles the alert so later normal transmission stays silent.
- Confirms Exit from the amplifier's tuning-status flag when no explicit exit acknowledgment is supplied. Stop/Exit wait longer for confirmation and accept bounded late replies; uncertain results are not retried.
- Clears stale “Automatic tuning ready” feedback when the amplifier leaves the waiting phase, including successful tuning and result dismissal. Preserves readiness for a new waiting tune and preserves pending/uncertain command warnings.
- Preserves the DX Caliber shared measurement when saving unrelated settings. Normal app identity/settings are retained; preview-specific identities and folders are not used.

Local candidate validation: 344 Python tests, 340 passed and four expected skips (two optional private captures and two Windows-only named-object checks); all eleven JavaScript suites passed, including the actual UI readiness regression. Swift typecheck and Mac build/signature verification passed. No live amplifier operations were executed.

Validation and limits: see TESTING-OM4001A.md for operator evidence and remaining fan-setting, native-theme and status-confirmed Exit checks. Manufacturer guidance on Stop while RF remains applied is outstanding; the automatic Stop-then-Exit workaround stays disabled. No manual-tuning controls are included. The operator supplies/stops RF and sets drive; the app never keys the radio.

OM Power Control 0.1.34 for Mac

- Adds amplifier-reported model, serial number, firmware and operating time; compact electrical readings; Load/Tune position percentages; cooling temperature; warning/fault displays.
- Adds monitoring-only OM4001A display profiles and simulator; OM3501A operating controls remain supported.
- Retries initial TCP connection failures for up to 60 seconds; operating commands and ended sessions are never automatically retried.
- PTT-on status revokes older idle evidence, including during tuning. Idle-looking status alone cannot release the transmit latch.
- Unsupported reported models remain monitoring-only regardless of saved label. Hard/high-voltage faults remain latched until reconnect after amplifier recovery; no automatic fault reset.
- Auto-tune Start/Exit reflect fault and identification-wait restrictions. The separately permitted fault-time Stop action remains available.

Validation: final PR revision: 295 Python tests (291 passed, four expected private-capture/Windows skips), all 7 JavaScript suites passed. User reports testing the OM3501A build and that it looks good; this is not exhaustive fault or full-range hardware validation. OM4001A operating controls remain blocked. Operator supplies/stops RF and sets drive power; the app never keys the radio.

Apple Silicon, macOS 14 or later. Close the previous app before replacing it; one client owns the amplifier connection. Existing station settings are retained.

OM Power Control 0.1.31 beta

- Adds Dismiss to completed auto-tune exit banners, including restored defaults and stopped-tune outcomes. Dismissal survives monitoring updates; a new tune shows its result again.

OM Power Control 0.1.30 beta

Apple Silicon · macOS 14 or later · by NY6C

New since 0.1.26:
- Automatic tuning on the verified OM-3501A: confirmed entry/readiness, live readings, Stop, and Exit.
- Operator supplies and controls RF; the app does not key the radio or adjust drive power.
- Green SUCCESSFUL AUTOTUNE banner with amplifier-reported automatic saving. The banner remains until Dismiss; each new successful tune shows it again.
- Clear distinction between successful tuning, defaults restored after RF interruption, and settings saved after Stop. Interrupted/stopped tuning is never reported as successful.
- Unexpected replies, delayed tuning status, connection loss and unanswered commands display warnings without automatic retries.
- Clear instruction: “Stop transmitting before clicking Exit auto-tune.”

Includes the existing configurable measurements, antenna display, compact/stay-on-top view, About menu, callsign badge and optional DX Caliber sharing through one amplifier connection. DXC’s embedded panel continues to provide its existing readings and power/mode controls; auto-tune controls are in the standalone app.

Validation: live operator checks of successful tune/save, entry/Exit, RF interruption/default recovery, and Stop/Exit acknowledgment. All six local auto-tune captures replayed in regression tests; 72 Python tests completed (70 passed, two unrelated optional capture tests skipped), plus JavaScript presentation and actual UI-handler checks.

Compatibility is established only for the tested OM-3501A. Other models remain monitoring only. Some abnormal amplifier responses and firmware behaviors remain unverified. An unanswered Stop/Exit sequence observed in the Windows client is handled as uncertain rather than automatically retried.

The app and DMG are Developer ID signed, Apple-notarized and stapled. No Python installation is required. Close other amplifier clients before connecting; one client owns the amplifier connection.
