# TetherHUD 1.0.1 audit

The baseline is the public v1.0.0 tag. The original PcHWmonitor implementation is the parent of the USB work, commit `0d3df1d` in the sanitized public history. That project supplied the sensor adapters, Android history and network profiles. The separate frame stream, ADB supervisor and landscape dashboard arrived in the fork.

## Findings and changes

| Priority | Observed cause and effect | Change |
| --- | --- | --- |
| High | The Windows package included LibreHardwareMonitor 0.9.4 with the older WinRing0 driver. An existing DLL bypassed runtime verification, and the EXE build could package arbitrary files from the vendor directory. | Use the official 0.9.6 archive with PawnIO support. Check the archive and each selected DLL, isolate the dependency directory and require verified PresentMon. Remove the unchecked cloudflared download. |
| High | LAN connection attempts were appended to a list already removed from the rate-limit table. Unauthenticated health data included serials, command errors and the ADB installation path. | Retain and bound per-address attempt history. Expose only transport and state. Bound incoming messages and reject malformed authentication data. |
| High | Android backup rules excluded the wrong DataStore and Room paths. Old socket callbacks could use a new connection's credentials or mark its state disconnected. | Exclude the actual directories. Scope credentials and callbacks to the socket, disable redirects, and require a welcome or valid legacy status before showing a connection. |
| High | Selecting the last CSV row let unrelated presenters replace the measured game. Combining by filename mixed multiple processes and swap chains. Display values and graph points could be repeated after the source stopped. | Score recent, separate presentation streams. Expire inactive data and keep the fast stream authoritative in protocol v2. |
| Medium | The v1.0.0 scheduler awaited slow hardware reads before fast samples and sometimes slept until the wrong deadline. A sampling exception could stop both streams. | Run two bounded periodic tasks with separate deadlines. Reuse the latest FPS snapshot for history and isolate failures. |
| Medium | PresentMon ran without clients, had no retry after early exit and used one global session. A second instance could touch USB before discovering a port conflict. | Bind first. Start capture on demand, use a per-port session, retry failed starts and release the trace after three idle seconds. |
| Medium | ADB could launch on unrelated emulators and network transports. A changed transport ID could retain a stale link. A silent tracker could wait forever for its first update. | Filter transports, refresh replaced connections and bound the first read. Keep event-driven tracking and configurable ports. |
| Medium | A frame could revive unavailable sensors. The UI could keep samples across sessions, label an unrelated fan as the GPU fan or wrap MS in narrow layouts. | Separate freshness timers, reset the graph on source changes, use only identified GPU fans, fall back to Intel graphics and size the instrument panel to usable bounds. |
| Medium | The source launcher could leave a partial virtual environment, lacked the Windows Python bridge in runtime dependencies, and continued after hash failures. | Recover incomplete installs and stop on failed verification. |
| Low | Graph samples in a bucket were pairwise averaged, overweighting the latest point. The graph reused the previous composition's snapshot. | Average all updates within a 200 ms bucket and mark gaps. |

## Frame measurement

PresentMon 2.6.1 runs outside the game. The [console schema](https://github.com/GameTechDev/PresentMon/blob/v2.6.1/README-ConsoleApplication.md) distinguishes application presentations from changes in displayed frames. The server reads case-insensitive CSV headers, tolerates absent optional columns and rejects invalid intervals. It uses monotonic arrival times for window membership and the measured intervals for rates. Pipe buffering can move an interval across a time bucket.

- Each application, process ID and swap-chain address has its own stream. The default 30-second window holds at most 60,000 intervals per stream. At most 64 candidate streams are retained. The fast sample period is 100 ms by default.
- Automatic mode ignores common browsers, overlays, launchers and desktop compositors. When both PIDs are available, a new process must own the foreground window or be a direct child of its owner. An active selection survives brief focus changes. Without PID information the selector relies on displayed frames and sustained activity. A foreground contender needs 650 ms to displace an active selection. A competing chain in the same process needs a sustained advantage. A stream with fewer than two samples in the last second loses eligibility.
- Process names cannot establish that an application is a game. Some engines and emulators render in a separate process. If the wrong renderer wins or a browser game is excluded, set `--fps-process` to the rendering executable. Manual targeting bypasses the exclusion list.
- **Presented FPS** is 1,000 divided by mean MsBetweenPresents in milliseconds. Current uses the latest half-second, falling back to the last two samples for a sparse stream. Average uses the full window. Min and max use nonempty one-second buckets, including partial ones.
- **Displayed FPS** uses the reciprocal mean of at least two valid recent MsBetweenDisplayChange values, excluding known dropped frames. It can differ from presented FPS. An absent value means display timing was unavailable.
- **1% low and 0.1% low** are 1,000 divided by nearest-rank p99 and p99.9 frame times. For N sorted values take one-based rank ceil(p × N). Other tools may average the slowest frames. Small windows can make both lows equal to the slowest frame rate.
- **Stutter** is the fraction of presented intervals strictly above the greater of twice p50 and 1,000/30 ms. The graph shows the mean of incoming sample averages and the largest reported peak in each 200 ms bucket. History length affects only the chart.

## Distribution and trust

The Windows build uses [LibreHardwareMonitor 0.9.6](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/tag/v0.9.6) following [Microsoft's WinRing0 advisory](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/microsoft-defender-antivirus-alert-vulnerabledriver-winnt-winring0). Keep Windows protections enabled. No driver installation is automated. The hardware available to the process determines which sensors appear.

The default listener uses IPv4 loopback, no LAN discovery, and a random per-run key. ADB passes the key to the Android activity. Use trusted computers and devices only. Local processes with command-line access may see launch arguments. The phone retains the profile in private app storage. Plain LAN WebSockets expose telemetry and credentials to the network. Use a protected connection for remote access. The optional [Cloudflare helper](https://developers.cloudflare.com/tunnel/reference/run-parameters/) is external and requires separate setup. No public tunnel is needed for USB.

The local keystore, build properties, machine-specific logs, traces and device identifiers must stay outside the release. Preserve the existing application ID and signing key for upgrades. The Windows executable requests elevation and has no Authenticode signature. Distribute the AGPL source and third-party notices with any future release.

## Validation

These are local observations from one Windows PC and one physical phone. The baseline was checked out separately from the public tag. The candidate uses Android version code 2.

| Check | Result |
| --- | --- |
| Server | 119 pytest cases passed. Test tooling reported deprecation warnings for the asyncio fixture scope and Starlette HTTP client. Coverage includes delayed sensor reads, process and swap-chain switches, stale samples, capture retries, port conflicts, malformed authentication, USB transport replacement, multiple simulated devices and serialized ADB commands. |
| Android | 157 JVM tests passed with no skips. The signed release build passed apksigner verification. Upgraded v1.0.0 in place on a Samsung Galaxy A54 running Android 15 (API 35), then installed the final candidate over the earlier test build. |
| USB | An authorized A54 on ADB port 5038 connected to the packaged server over loopback with LAN fallback disabled. Checked restart of the Android app and Windows server, including a new authentication key. Removing the test reverse mapping led to recovery within 19 seconds. During a separate ADB reconnect the transport ID changed, the phone disconnected and the authenticated client count recovered in 2.1 seconds. A physical cable pull was not confirmed. Stopping the last client left no active PresentMon process or TetherHUD trace after seven seconds. |
| Screen layout | Inspected the physical 2340 × 1080 landscape dashboard. A clean API 34 emulator install on ADB port 5037 also ran at 1280 × 720 and 1920 × 1200, including 1.3× system font scaling on the tablet layout. The frame-time unit stayed on one line. The instrument grid caps its font scale at 1.08×. Settings retain system scaling. |
| Packaging | Built the PyInstaller EXE and ran it with live CPU, GPU and memory sensors. Both APKs have the same signing certificate. Verified all three candidate hashes and the license archive. Searched unpacked APK and EXE content for the known private serial, local user and checkout paths, key file and private-key markers. No matches. This targeted check cannot rule out every possible secret. |
| TLS | Used OpenSSL and the Python launcher code to generate a temporary certificate and SPKI pin. An authenticated WebSocket client trusting that certificate received welcome, status and frame messages over TLS on loopback with simulated telemetry. Android certificate pairing over LAN was outside this check. |
| Dependencies | After updating build tooling, pip check reported no broken requirements. An OSV query returned no matches for 45 installed Python packages and separate checks of OkHttp, Kotlin stdlib and ZXing Android Embedded. This covers selected versions only. It excludes the full Android transitive graph and native drivers. |

### Measurements

The USB runs used the Python server with simulated readings on the physical A54, a 12-second warm-up and 30 seconds of observation. CPU time is relative to one logical core. Windows RSS is the mean of one sample per second. Phone PSS is a single dumpsys meminfo reading. Frame counts and percentiles come from dumpsys gfxinfo after a reset. The simulator varies between runs. The repeat ran with the emulator closed.

| Metric | v1.0.0 | Candidate | Candidate repeat |
| --- | ---: | ---: | ---: |
| Python CPU | 3.95% | 1.35% | 1.04% |
| Python RSS | 62.83 MiB | 62.93 MiB | 62.73 MiB |
| Android PSS | 110,973 KiB | 88,978 KiB | 85,418 KiB |
| Android p50 / p95 / p99 | 18 / 32 / 40 ms | 20 / 29 / 34 ms | 20 / 29 / 34 ms |
| Android janky frames | 194 / 528 (36.74%) | 246 / 573 (42.93%) | 248 / 581 (42.69%) |

The candidate reduced the longest measured frame times but missed a larger fraction of rendering deadlines in both runs. The dashboard now batches chart strokes and limits redundant notifications. The jank regression remains open. These short trials do not establish battery life, thermal behavior or game performance.

| Focused comparison | v1.0.0 | Candidate |
| --- | ---: | ---: |
| Frame messages in 6.6 s with a 150 ms sensor read every second, 100 ms frame target | 40 | 66 |
| Sensor messages in that run | 6 | 7 |
| Valid PresentMon CSV row, median CPU time | 12.50 µs | 8.12 µs |
| Statistics over 7,200 intervals, median CPU time | 2.93 ms | 1.56 ms |

The microbenchmarks used five rounds of 25,000 parses or 80 statistics calls. The input was a verified PresentMon 2.6.1 row and a synthetic single stream at approximately 240 FPS for 30 seconds. They exclude capture, candidate selection, network and rendering cost.

In a separate 20-second packaged run with two clients and a manually selected desktop presenter, the two Windows server processes together used 4.1% of one logical core and 144.43 MiB of summed RSS. PresentMon used 0.3% and 13.61 MiB. Summing RSS can count shared pages twice. No equivalent packaged baseline was captured.

### FPS evidence and limits

A 12-second PresentMon 2.6.1 trace contained 999 rows. An independent calculation using raw CSV times for a single desktop swap chain (619 intervals) matched the adapter for 53.7 average FPS, 48.5 current FPS, 20.63 ms frame time, 2.0 and 1.9 FPS lows, 11 stutters and 29.5 displayed FPS. This cross-check uses the same underlying capture. It does not establish agreement with a second FPS counter.

The packaged server delivered 65 hardware messages and 44 distinct frame updates over 65 seconds with that utility explicitly targeted. The utility presented intermittently and samples arrived in bursts. The 100 ms server timer cannot guarantee ten fresh measurements per second. The dashboard can show gaps when the trace stalls. Automatic mode excludes that utility.

A separate 310-second automatic run delivered 310 hardware updates to the test client, including during the phone's ADB reconnect. The server ignored the desktop utility but briefly selected Windows Terminal near the end. The final change excludes Windows Terminal and Windows console hosts from automatic selection. A regression test covers initial acquisition, sustained focus changes during a game and manual override. Unrecognized foreground programs can still present frames.

The rebuilt EXE delivered 51 sensor messages and zero frame messages in a 50-second desktop check. The A54 showed the live sensors, USB connection and unavailable FPS placeholders. The timings and manual capture measurements above were taken before the final console exclusion.

In an earlier Windows session Rainbow Six Siege was running, but targeted and unfiltered PresentMon traces reported substantial ETW event loss and no usable game rows. The failure persisted after the game closed. Desktop capture worked in the next session. The cause remains unresolved. No live Siege or RTSS accuracy claim follows from the CSV comparison.

## Release decision

Recommend 1.0.1 for this corrective change set. Keep it unpublished pending a real game counter comparison and further A54 rendering investigation. For the game check, compare the selected renderer and a synchronized interval against a separate counter, switch to another application and back, then exit the game and confirm that the dashboard clears its metrics.

Android identified TetherHUD as the window keeping the A54 awake. Long-duration drift, battery drain, prolonged AMOLED mitigation, screen-wake behavior across OEMs, screen-reader accessibility, older Android versions, simultaneous physical phones, other GPU vendors, optional LAN pairing and public tunnel operation still need field validation. The USB test used loopback with normal ADB permissions. It did not disable the phone's radios or physically isolate the PC from the internet.
