# Manual tuning

Supported identifiers: OM3501A, OM2501A and OM4001A, with an actual INFO reply and firmware 3.16 or later. A saved model label alone cannot unlock manual commands. Unknown or older firmware remains blocked. This is a standalone development feature; DX Caliber and restricted/read-only sessions cannot issue manual commands.

Manual tune… opens a window without contacting the amplifier. With RF off and the amplifier in Operate, Start manual tuning requests its admin password (Remember stores only after POK). P / ACK / password; / POK precedes M / MAN, followed by & to read current TU/LO positions. The app does not set initial positions; whether M preserves a completed auto-tune must be verified on hardware. OM2501A basic controls remain disabled: use the amplifier to select Operate.

Tune −/+ sends < or >; Load −/+ sends - or +. Each click sends once and waits for the matching TU/LO return. Values are reported in 1/30-percent units. The manufacturer protocol does not specify the movement size per command, so no numeric step size is promised. No auto-repeat, simultaneous command or automatic retry.

The window shows frequency, numeric green/brown/red SWR, positions and output power. OM3501A and OM2501A additionally show Iscreen. Unavailable/stale readings display dashes. Hiding or closing the window does not save or exit manual tuning; the main-page button reopens it. The app never keys the radio or changes drive power.

Save and exit sends S and waits for SAVE. Exit without saving sends * and waits for ESC. Both require RF off; PTTOFF alone does not confirm Save/Exit. Missing acknowledgment remains uncertain: check the amplifier and reconnect to reassess, without blindly retrying. A non-tuning status can show that manual mode ended but does not establish a save acknowledgment.

Manual tuning was tested by the OM3501A operator on firmware 3.42. For any model or firmware not tested on your station, confirm entry preserves intended starting positions, direction/size and returned positions for each single step, and distinct Save/Exit outcomes. Use manufacturer tuning/drive instructions and a suitable load. The rev.4 protocol explicitly exposes manual adjustment commands but also includes a general PTT command caution; obtain manufacturer confirmation of the permitted under-RF manual procedure before RF testing. The software allows only single-step adjustments under fresh manual/RF state; this is not approval of a hardware procedure. Start with RF-off entry/readback/exit checks. No deliberately induced faults or automated equipment tests are required.

The in-memory simulators use a synthetic 0.1-percent step and restore entry positions on discard to exercise UI/control behavior. Those are test fixtures, not independently verified amplifier semantics. Do not infer native/hardware acceptance from simulation tests.

OM3501A automatic tuning now uses the same amplifier-side admin unlock and accepted local password store as manual tuning. P / ACK / password; / POK must complete before L. This Ethernet protocol is not encrypted; no password is returned to the UI or included in diagnostic traces. Legacy restricted readiness/RF-tune socket policies do not authorize P or password bytes and therefore refuse this flow rather than expanding their command allowance.
