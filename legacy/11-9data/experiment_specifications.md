**Yes—two laptops plus two ESP32 transmitters are a reasonable setup for a controlled RSSI experiment, and one receiver is fine.** Compare RSSI for all four devices; save ESP32 CSI as optional extra data.

**The current code needs fixes before collection:** the firmware emits labeled CSI and laptop `PKT` records, but the logger rejects those formats. The offline C3 ingestion format is already supported.

I saved a complete field guide (implementation/experiments/four_device_rssi/README.md), position template (implementation/experiments/four_device_rssi/poses.csv), ground-truth template (implementation/experiments/four_device_rssi/truth_real001.json), and laptop traffic generator (implementation/experiments/four_device_rssi/traffic.py). These are in your local checkout and must be transferred or pushed before using them on the Pi.

## 1. Recommended physical setup

These are **starting experimental settings**, not proven distance thresholds.

|Item|Starting setup|
|---|---|
|Group 1|Mac laptop `LAP1` beside transmitter `ESP1`|
|Group 2|Windows laptop `LAP2` beside transmitter `ESP2`|
|Within each group|ESP32 roughly **6 inches from the laptop’s nearest case edge**|
|Distance between groups|**10 ft**, measured along the track|
|Distance from track|Both groups approximately **3 ft to the same side**|
|Receiver positions|**10 positions, 2 ft apart**, covering 18 ft|
|Each stop|**2 seconds settling + 10 seconds recording**|
|Repetitions|Three complete baseline runs|
|Receiver|One ESP32 mounted on the robot with the Pi|

You need **three ESP32s total**: two transmitters and one receiver.

Use this layout, measuring along the track from the first receiver stopping point:

```
           LAP1 + ESP1                    LAP2 + ESP2
           x = 4 ft                      x = 14 ft
           y = 3 ft                      y = 3 ft


Robot track, y = 0:

P01 P02 P03 P04 P05 P06 P07 P08 P09 P10
 0   2   4   6   8  10  12  14  16  18 ft
```

Leave the unused 2.6 ft of your track as end clearance. Position marks refer to **the receiver antenna**, not the robot’s bumper.

Keep both laptop lids open at a fixed angle. Put ESP32 antennas beside the laptops rather than on or underneath their metal cases. Keep transmitter heights consistent, preferably near receiver height where practical.

Mount the receiver firmly on a nonmetal support, away from robot metal and motor wiring. Keep its antenna orientation and the robot’s heading consistent between baseline runs.

## 2. Prepare the network and devices

1. **Use the phone hotspot in 2.4 GHz mode.** Connect both laptops and the Pi. Keep the phone stationary and outside both groups.
    
2. **Find the hotspot’s actual channel.** On Windows, run:
    
    ```
    netsh wlan show interfaces
    ```
    
    Record the channel number. Microsoft documents this command for inspecting the connected wireless interface. [Windows troubleshooting guide](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting)
    
3. **Match that channel everywhere.** Configure the receiver and both ESP32 transmitters to use it. ESP-NOW and an associated Wi-Fi network must use the same channel. [Espressif guidance](https://github.com/espressif/esp-faq/blob/master/docs/en/application-solution/esp-now.rst)
    
    Your `platformio.ini` currently explicitly sets:
    
    ```
    -DCSI_CHANNEL=6
    ```
    
    Change that setting if the hotspot uses another channel. Also set `capture.expected_channel` in a copied experiment configuration to the same number.
    
4. **Keep laptop identities stable.** On this hotspot, use Mac’s **Fixed** private address setting, or Off, and turn Windows per-network random hardware addresses Off. Record the Wi-Fi address actually used after connection, then verify the firmware maps it to the correct label. [Apple settings](https://support.apple.com/guide/mac-help/use-a-private-wi-fi-address-on-mac-mchlb1cb3eb4/mac), [Windows settings](https://support.microsoft.com/en-au/windows/experience/connectivity-networking/connect-to-a-wi-fi-network-in-windows)
    
5. Disable laptop sleep during the recording. Keep lids, device placement, power cables, and phone position unchanged.
    

**Laptop feasibility:** the receiver can measure RSSI from laptop transmissions without requiring laptop CSI. However, idle laptops may not produce enough observable traffic. Generate steady **outgoing** traffic throughout the experiment.

## 3. Generate steady laptop traffic

The included helper sends ordinary UDP packets. **It does not manufacture RSSI measurements.** The ESP32 must independently hear those transmissions.

On the Pi, from the repository root:

```
python3 implementation/experiments/four_device_rssi/traffic.py receive
```

Find the Pi’s hotspot IP using `hostname -I`. It may differ from its campus-network IP.

Copy `traffic.py` onto both laptops. In its containing directory, run:

**Mac:**

```
python3 traffic.py send --host PI_IP --rate 20
```

**Windows, with Python installed:**

```
py -3 traffic.py send --host PI_IP --rate 20
```

Replace `PI_IP` with the actual address. Verify the Pi receives traffic from both laptops.

Use a fixed transmission interval on both ESP32 transmitters too—for example, **50 ms**, giving a target of 20 sends/second. Your PlatformIO configuration currently sets `TX_INTERVAL_MS=20`; adjust that setting if adopting 50 ms.

The number of packets sent and the number captured will differ. Measure the actual saved counts.

## 4. Conduct the experiment

**Do this only after the code fixes below pass a stationary check.**

1. Label the devices `LAP1`, `ESP1`, `LAP2`, and `ESP2`.
2. Tape down the ten stopping positions and place the two groups as shown.
3. Photograph the setup and record heights, channel, traffic rates, and firmware version.
4. Start collection and all four transmitters.
5. **Before moving, record a 10-second stationary test.** Confirm all four IDs reach disk. Aim for **at least 50 valid observations per device** in that window.
6. If a device is missing, fix its traffic, channel, address mapping, or parser. If counts are too low, increase the fixed recording duration and repeat the check.
7. Move to P01 and stop the motors.
8. Wait two seconds for settling.
9. Trigger `CAPTURE_START` for P01 and confirm its receiver-timestamped event was saved.
10. Stay still for ten seconds, or the longer duration selected during preflight.
11. Trigger `CAPTURE_END` and wait for acknowledgment **before moving**.
12. Repeat at P02 through P10.
13. Stop collection cleanly and check the files.
14. Repeat twice more using separate trial IDs and capture directories.

Keep people out of the path between transmitters and receiver during stationary recordings.

**Five-second stops:** they may work after validation, but start with approximately **12 seconds total per stop**. Settling time is separate from recording time.

For an additional control, swap ESP1 and ESP2 between the laptop locations and repeat a fresh trial. Keep their IDs unchanged and record the new truth beforehand. Successful associations should follow the new physical pairs.

## 5. What the code currently supports—and required changes

This audit describes the inspected checkout; verify the Pi and flashed firmware match it.

|Component|Current support|
|---|---|
|One-receiver RSSI inference|Supported|
|Four-device `observed-csv` ingestion|Supported|
|Pearson baseline and truth-based evaluation|Supported|
|Pi headless TCP/serial collection|Implemented for legacy CSI|
|Saving received pose markers|Implemented in the logger|
|Two laptop RSSI sources|Present in firmware|
|Two separately identified ESP32 transmitters|Requires firmware changes|
|Labeled CSI/`PKT` conversion to C3 CSV|Requires logger changes|
|Receiver-clock pose-event generation/control|Requires implementation|
|Firmware TCP sender|Not present in the inspected `main.cpp`; output is serial|

The blocking mismatch is:

```
Firmware CSI:  CSI,ms,rssi,channel,n,ESP,magnitudes...
Logger expects: CSI,ms,rssi,channel,n,0,magnitudes...
```

The logger also rejects `PKT` records. I verified that a transmitter label in the legacy sentinel field is rejected.

Required changes:

1. **Firmware:** replace the single ESP32 source filter with mappings for `ESP1` and `ESP2`; carry the correct transmitter label on every measurement.
2. **RSSI path:** preserve usable RSSI even when optional CSI fails a length check. Avoid counting the same ESP32 frame twice.
3. **Logger:** add explicit support for labeled CSI and `PKT` records, then convert both to the same headered RSSI file.
4. **Pose control:** provide START/END commands that the receiver timestamps using its own `millis()`. Pi wall-clock timestamps cannot substitute for that clock.
5. **Validation:** test all four IDs, format conversion, event joins, and movement exclusions before physical collection.

The resulting `observations.csv` should look like this—illustrative values for channel 6:

```
device_time_ms,device_id,rssi_dbm,channel
10010,LAP1,-48,6
10012,ESP1,-44,6
10018,LAP2,-64,6
10020,ESP2,-61,6
```

Use the actual hotspot channel. The current adapter rejects extra columns such as `source_type`; keep those in session metadata. Optional CSI has a specifically supported `csi_magnitudes_json` column.

For the first experiment, USB serial from RX to Pi is a workable transport after these parser fixes. Use TCP when the matching firmware sender is ready.

The field guide (implementation/experiments/four_device_rssi/README.md) contains the exact `ingest-capture → infer → evaluate` commands and templates.

## 6. What successful data should look like

**Successful collection:**

- Four stable device IDs appear at all ten positions.
- Every position has a complete START/END window.
- Counts meet the chosen target.
- Channel and receiver clock remain consistent.
- Movement samples are excluded during ingestion.
- Malformed records and firmware queue losses are reported.

**Expected RSSI pattern:**

- `LAP1` and `ESP1` generally become stronger—less negative RSSI—near **P03**.
- `LAP2` and `ESP2` generally become stronger near **P08**.
- After centering, devices in each pair have more similar trajectories than devices across groups.
- Absolute signal strengths can differ substantially. Indoor multipath can create dips and shift peaks.

**Successful grouping:**

```
{LAP1, ESP1}
{LAP2, ESP2}
```

The ideal result is pairwise **F1 = 1.0** and group-count error **0**, repeated across trials. Merely predicting two groups is insufficient: two incorrect pairs also have zero count error.

Compare graph results with Pearson results and retain failed runs. A correctly recorded experiment with poor grouping accuracy is still useful evidence about whether this RSSI representation works in your room.

The new traffic helper passed a local loopback check, and the pose/truth templates were validated. Physical capture and the required firmware/logger integration remain to be verified.