# LiDAR Integration Report: VLP-16 + 2× Livox Mid-360

Date: 2026-11-30 · Machine: laptop `aimslab-Legion-5-15IAX10` (192.168.1.100) · ROS 2 Humble

Companion document: [LIDAR_TROUBLESHOOTING.md](LIDAR_TROUBLESHOOTING.md) — the short version for diagnosing problems on a new machine.

---

## 1. Summary

**Goal:** connect three LiDARs (one VLP-16 at the front, Livox Mid-360 at rear-left and rear-right) through a MikroTik switch, and trace the pipeline from the drivers to `/sensing/lidar/concatenated/pointcloud`.

**Latest measured results** (while the Livox units were streaming normally):

| Topic | Hz | Points/scan |
| --- | --- | --- |
| `/sensing/lidar/top/pointcloud_before_sync` | 10.00 | ~27,000 |
| `/sensing/lidar/rear_left/pointcloud_before_sync` | 10.00 | ~20,000 |
| `/sensing/lidar/rear_right/pointcloud_before_sync` | 10.00 | ~20,000 |
| `/sensing/lidar/concatenated/pointcloud` | 9–10 | ~67,000 (sum of all three) |

**Status:**
- ✅ Full pipeline for all three LiDARs; topic and frame names match at every stage; concatenation runs at 10 Hz
- ✅ Livox positions use tape measurements; heading (yaw) confirmed from the data
- ✅ Vehicle-body points cropped out per LiDAR (self/mirror crop)
- ⚠️ Livox data intermittently stops — suspected cause is Livox Viewer on the Windows PC at `192.168.1.199` (not yet confirmed)
- ⚠️ Rear-left Livox height must be re-measured; lateral (y) offsets were not measured
- ⚠️ GPU crashed during the full Autoware run (reboot required) — unrelated to LiDAR
- ⛔ Nothing has been committed yet

---

## 2. Hardware and network

| Device | IP | Identity | MikroTik port | Notes |
| --- | --- | --- | --- | --- |
| Laptop (driver host) | 192.168.1.100 | NIC `enp129s0` | — | Single NIC for all sensors |
| NUC | 192.168.1.30 | — | — | Same ROS_DOMAIN_ID 7 |
| VLP-16 ("top" in code) | 192.168.1.201 | MAC 60-76-88-38-85-3e | — | Now set to 600 RPM = 10 Hz |
| Livox Mid-360 rear_left | 192.168.1.202 | sn 47MCN950031095 | ETH2 | Mounted upside down |
| Livox Mid-360 rear_right | 192.168.1.203 | sn 47MCN8F0031062 | ETH7 | Mounted upside down |
| Windows PC (Livox Viewer) | 192.168.1.199 | MAC 18:3d:2d:25:4d:0c | ETH8 | Does not answer ping |
| MikroTik gateway | 192.168.1.1 | — | — | |

Livox mounting pose (relative to `base_link` = ground below the rear-axle center; x forward, y left, z up):
x = −0.16 m, y = ±0.38 m, z = 1.34 m, roll = 180° (upside down), pitch = 0°, yaw = 180° (LiDAR +X points rearward)

---

## 3. Pipeline after the fixes

```
VLP-16 (192.168.1.201, UDP broadcast)
  └─ nebula velodyne_ros_wrapper → crop_box_filter_self → crop_box_filter_mirror
     → distortion_corrector → ring_outlier_filter
     → /sensing/lidar/top/pointcloud_before_sync            (frame: velodyne_top)

Livox Mid-360 ×2 (192.168.1.202/.203) ── one livox_ros_driver2 (multi_topic=1)
  ├─ /sensing/lidar/livox/lidar_192_168_1_202 → livox_tag_filter_rear_left
  │     → rear_left/tag_filtered/pointcloud → crop_box_filter_self → crop_box_filter_mirror
  │     → /sensing/lidar/rear_left/pointcloud_before_sync    (frame: sensor_kit_base_link)
  └─ /sensing/lidar/livox/lidar_192_168_1_203 → livox_tag_filter_rear_right
        → (same) → /sensing/lidar/rear_right/pointcloud_before_sync

concatenate_data (matching_strategy: naive, output_frame: base_link)
  → /sensing/lidar/concatenated/pointcloud → localization, perception
```

---

## 4. Timeline

1. Checked the actual code: `main` only had the VLP-16 plus a relay bypassing concatenation; the skill docs and a local note described Livox work that does not exist in git.
2. Identified the real Livox IPs with the Livox SDK and found an IP clash with the Velodyne → the user re-addressed them to .202/.203.
3. Wrote the Livox launch/config/URDF/calibration and enabled real concatenation.
4. Build failed (SDK path) → fixed → nodes crashed (port clash, `ignore_tags`) → fixed.
5. Tested through the wrong entry point → switched to `tier4_sensing_component` + vehicle TF.
6. Concatenation ran at 5 Hz → traced three causes (matching strategy, VLP at 20 Hz, two Livox drivers fighting) → fixed all → 10 Hz.
7. The user saw wrong positions in RViz → applied tape measurements, confirmed yaw from data, added body cropping.
8. Ran full Autoware → GPU crashed (reboot required) and Livox data intermittently stopped → Livox Viewer suspected.
9. Wrote the runbook, this report, and the upstream patch.

---

## 5. All problems: symptom → evidence → cause → fix

### P1 — Documentation did not match the code
- **Symptom:** the `autoware-integration` skill and `note_add_yolox_camera` claimed two Livox units already existed behind a `launch_livox` switch.
- **Evidence:** `git log --all -S launch_livox` in the sensor kit repo found nothing; `lidar.launch.xml` on `main` had only the VLP-16 and a `topic_tools relay`.
- **Cause:** that work lived elsewhere (possibly on the NUC) or was lost without a commit.
- **Fix:** rebuilt everything on `main`; updated the skill's "Current state" to match reality.
- **Lesson:** check the real code before trusting documentation.

### P2 — Livox IP clashed with the Velodyne
- **Symptom:** ping showed .201/.202 but not which device was which.
- **Evidence:** `livox_lidar_info_get` returned Mid-360 units at both .201 and .202 (the Velodyne was not plugged in at the time); `.199` did not respond.
- **Cause:** one Livox had been set to .201, the Velodyne's IP in the code.
- **Fix:** the user re-addressed the Livox units to .202 (rear_left) and .203 (rear_right); confirmed again with the SDK.
- **Lesson:** ping/ARP cannot identify Livox units. Use `~/Livox-SDK2/build/samples/livox_lidar_info_get/livox_lidar_info_get <config.json>`, which reports the real IP and serial.

### P3 — `livox_ros_driver2` failed to build
- **Symptom:** `CMake Error: Could not find LIVOX_LIDAR_SDK_LIBRARY`, followed by 8 aborted packages and 19 unprocessed.
- **Cause:** `CMakeLists.txt:249` calls `find_library(... /usr/local/lib REQUIRED)`, but the SDK was installed in `~/.local/lib`, which is not in `CMAKE_PREFIX_PATH`. The aborted packages are a cascade, not separate bugs.
- **Fix:** build with `--cmake-args -DCMAKE_PREFIX_PATH=$HOME/.local` (or install the SDK to `/usr/local`).
- **Verified:** 46 packages built, exit code 0.

### P4 — Second Livox reported `Init lds lidar fail!`
- **Cause:** at the time, two driver processes ran with the same host ports (56101/56201/56301/56401) in both configs; the second process could not bind them (`LivoxLidarSdkInit` returned false).
- **Interim fix:** moved rear_right to a 57xxx port block. The real cause was P9, and this was superseded by the single-driver design.

### P5 — `autoware_livox_tag_filter` crashed on startup
- **Symptom:** `InvalidParameterValueException: parameter 'ignore_tags': No parameter value set` (exit −6).
- **Cause:** the upstream param file sets `ignore_tags: []`, an empty list with no element type that rcl cannot turn into `std::vector<int64_t>`; the node declared the parameter with no default.
- **Attempts that did not work:**
  - `<param name="ignore_tags" value="[]" type="list_of_int"/>` → launch_ros parsed `"[]"` as a list of strings → TypeError
  - A custom YAML with no keys under `ros__parameters` → rcl could not parse it (`No value at line 2`)
- **Fix used:**
  1. Changed `livox_tag_filter_node.cpp` to declare the parameter with default `std::vector<std::int64_t>{}`.
  2. Our launch does not load the upstream param file.
  3. Exported as `patches/0002-fix-autoware_livox_tag_filter-default-ignore_tags-to-empty.patch`, because `autoware_universe` is a plain upstream clone and a fresh checkout would lose the change (`git apply --check` passes).

### P6 — Testing through the wrong entry point
- **Symptom:** topics without the `/sensing` prefix, `concatenate_data` never loaded, LiDAR TF frames missing.
- **Cause:** running `autobus_sensor_kit_launch sensing.launch.xml` directly. The `/sensing` namespace comes from `tier4_sensing_launch`, `pointcloud_container` from `tier4_sensing_component`/`autoware.launch.xml`, and TF from `robot_state_publisher` in `tier4_vehicle_launch`.
- **Fix:** created `lidar_bringup_test.launch.xml`, which combines all three.

### P7 — Concatenated output at exactly 5 Hz
- **Symptom:** 5.00 Hz; the log showed `Topic '...' already exists in the collector. Check the timestamp`.
- **Cause:** the config used `matching_strategy: advanced` with all offsets at 0, but the LiDARs are not hardware time-synchronized, so clouds never landed in the same collector and every collector waited the full `timeout_sec = 0.2` → 1/0.2 = 5 Hz.
- **Reference:** `autoware_pointcloud_preprocessor/docs/concatenate-data.md`: "If the user does not synchronize the point clouds, please set matching_strategy.type to naive."
- **Fix:** `matching_strategy: type: naive`.
- **Note:** I initially said 5 Hz was normal. That was wrong.

### P8 — VLP-16 at 20 Hz drove concatenation to 0 Hz
- **Symptom:** top at 20 Hz (single publisher, not duplicated data); the log showed `Reset the oldest collector because the number of processing collectors is equal to the limit of (3)`.
- **Evidence:** `curl http://192.168.1.201/cgi/settings.json` → `"rpm":1198`.
- **Cause:** a new collector every 50 ms filled the limit of 3 within 150 ms, before the 200 ms timeout, so collectors were discarded without publishing (together with P9, where rear_right never arrived).
- **Fix:** set the device through the same HTTP API nebula uses:
  ```
  curl -X POST --data "rpm=600" http://192.168.1.201/cgi/setting
  curl -X POST --data "submit"  http://192.168.1.201/cgi/save
  ```
  Read-back shows rpm = 600 with all other settings unchanged (original settings were saved first).
- **Do not:** fix this with `setup_sensor=true`. Nebula would also write `host_ip` (`0.0.0.0` in our launch) over the Velodyne's data destination (currently `255.255.255.255`), plus tport/return mode/fov, and the Velodyne stream would stop. A warning comment is in `lidar.launch.xml`.

### P9 — One Livox driver process per LiDAR (design error)
- **Symptom:** rear_right sometimes at 10 Hz, sometimes 0.
- **Cause:** the Livox SDK discovers and claims every Mid-360 on the LAN regardless of `lidar_configs`, so the two processes fought over where each unit sends its data.
- **Reference:** `livox_ros_driver2/README.md` item 3: put multiple LiDARs in the `lidar_configs` of one config; item 4: separate launches only for hosts with multiple NICs.
- **Fix:** one driver (`livox_mid360_config.json`) with `multi_topic=1` → one topic per LiDAR.
- **Side effect:** a single driver can stamp only one `frame_id`, so the driver transforms points into `sensor_kit_base_link` using `extrinsic_parameter` in the JSON → the Livox pose now lives in two places (see P11).

### P10 — `ros2 topic hz` printed nothing
- **Symptom:** only "Terminated", even though the topic had a publisher.
- **Cause:** under the load of several large clouds, the CLI did not receive data within its window.
- **Fix:** use `tools/measure_lidar_rates.py` (rclpy subscriber, sensor-data QoS), which prints Hz and point count for every topic.

### P11 — Livox positions wrong (below ground, tilted, not overlapping the Velodyne)
- **Symptom (RViz):** Livox boxes below the ground, tilted 40°; the orange clouds formed tilted sheets that did not match the walls seen by the Velodyne.
- **Cause:** the initial pose was guessed from the `velodyne_left/right` URDF entries (z = −0.277 m), and `sensor_kit_base_link` sits exactly at `base_link` (ground level).
- **Fix:**
  1. Used tape measurements: 1.34 m high, 0.16 m behind the rear axle, mounted upside down, logo facing rearward.
  2. Confirmed yaw from data: aligned raw Livox points against the Velodyne cloud every 5° → 180° is a clear winner (overlap 0.43 vs ≤0.16 for any other angle).
  3. y = ±0.38 (half the vehicle width; the data gave +0.37/−0.39).
- **Details to watch:**
  - **JSON units:** x/y/z are integer millimeters, roll/pitch/yaw are degrees, rotation order Rz·Ry·Rx (verified in `pub_handler.cpp:339-364`). The YAML uses meters/radians.
  - **0.0377 m offset:** `livox_horizon_macro` adds 0.0377 m along the mount's own z axis to reach the measurement frame. Upside down, that axis points down, so the mount z in the YAML is 1.3777 to put the measurement frame at 1.34.
  - **Always edit both places together:** `sensor_kit_calibration.yaml` (in both description and individual_params) and `livox_mid360_config.json`.
- **Verified:** `tf2_echo base_link livox_rear_left` → (−0.160, 0.380, 1.340), RPY (π, 0, π), matching the JSON.
- **Open:** for rear_left the data search preferred z ≈ 1.69 m (rear_right confirmed 1.34 m) → re-measure. Not yet calibrated per the manual (`calibrating-sensors`: manual → TIER IV CalibrationTools mapping-based lidar-lidar, which is not installed yet).

### P12 — Points on the vehicle body
- **Cause:** the Velodyne has self/mirror crop in `nebula_node_container.launch.py`, but the Livox path only had the tag filter.
- **Fix:** added `livox_preprocessor.launch.py`, which loads two `CropBoxFilterComponent` nodes per Livox into `pointcloud_container`, computing the box from vehicle_info the same way nebula does (x −0.22…1.25, y ±0.38, z 0…1.6) and the mirror box from `mirror.param.yaml`.
- **Verified:** nodes load and run at 10 Hz. The actual cropping effect still needs to be measured after the pose fix (when measured, the pose was still wrong, so body points were not inside the box).

### P13 — Livox data intermittently stops (open)
- **Symptom:** the driver logs `Init lds lidar success!` and receives the first frames, but in some runs data then stops with no error.
- **Evidence:** `/proc/net/udp` for ports 56301 (points) and 56201 (status) shows rx_queue = 0 and drops = 0 → the LiDARs are not sending to this host (the driver is not stuck), while the Livox units still answer ping.
- **Suspect:** `192.168.1.199` (the Windows PC on ETH8) running Livox Viewer, which claims Mid-360 units for itself.
- **Next step:** close Livox Viewer (or unplug ETH8) and run again to confirm.
- **Correction:** I first ruled out the NUC because DDS showed no duplicate nodes. That check is invalid if the NUC uses a different RMW (P16).

### P14 — GPU crash during the full Autoware run (unrelated to LiDAR)
- **Symptom:** `lidar_centerpoint` → `cudaErrorDevicesUnavailable`; the traffic-light container segfaulted.
- **Evidence:** kernel log `NVRM: Xid 31 ... MMU Fault` and `Xid 154 ... Node Reboot Required`; a minimal CUDA test failed too (`cudaGetDeviceCount` → unknown error).
- **Fix:** reboot. If it recurs on every Autoware start, investigate the NVIDIA driver with the RTX 5060 separately.

### P15 — `gyro_bias_estimator_node` crashes (pre-existing, unrelated)
- `UninitializedStaticallyTypedParameterException: angular_velocity_offset_x` on every start. Not touched.

### P16 — RMW mismatch between machines (open)
- The laptop's `~/.bashrc` sets `RMW_IMPLEMENTATION=rmw_cyclonedds_cpp`, while earlier notes say both machines use fastrtps. If the NUC uses fastrtps, the two machines cannot see each other.

### Minor issues along the way
- `--symlink-install` leaves symlinks in `install/` for deleted config files → removed only dangling symlinks with `find ... -xtype l -delete`.
- `ros2 launch <pkg> <subdir/file>` does not find files in a subfolder → use the full path, or include via `$(find-pkg-share ...)`.

---

## 6. Mistakes made by the AI during this work (for learning)

| Mistake | Impact | Correct approach |
| --- | --- | --- |
| Trusted the skill/note "Current state" without checking code | Wrong starting point | Check git and files first |
| Designed Livox as one driver per unit | Intermittent Livox dropouts | Read the driver README before designing |
| Called 5 Hz "normal" | Closed the issue too early | A rate equal to 1/timeout is a red flag |
| Used a pose guessed from the URDF | Points below ground | Ask for real measurements up front |
| Ruled out the NUC with a DDS check | Wrong conclusion | Check RMW first |
| Tried XML/YAML fixes for `tag_filter` first | Two wasted rounds | Fix the root cause (C++ default) |

---

## 7. Files changed

**Repo `src/sensor_kit/autobus_sensor_kit_launch`** (has its own remote):

| File | Change |
| --- | --- |
| `autobus_sensor_kit_launch/launch/lidar.launch.xml` | Added Livox, disabled relay, enabled `pointcloud_preprocessor`, `setup_sensor` warning |
| `autobus_sensor_kit_launch/config/concatenate_and_time_sync_node.param.yaml` | 3 input topics, `matching_strategy: naive` |
| `autobus_sensor_kit_launch/launch/lidar_bringup_test.launch.xml` | New: LiDAR-only test launch |
| `autobus_common_sensor_launch/launch/livox_mid360.launch.xml` | New: single driver + 2 tag filters + crop |
| `autobus_common_sensor_launch/launch/livox_preprocessor.launch.py` | New: self/mirror crop per Livox |
| `autobus_common_sensor_launch/config/livox_mid360_config.json` | New: host/ports + extrinsics for both units |
| `autobus_common_sensor_launch/package.xml` | exec_depend `livox_ros_driver2`, `autoware_livox_tag_filter` |
| `autobus_sensor_kit_description/urdf/sensor_kit.xacro` | TF macros `livox_rear_left/right` |
| `autobus_sensor_kit_description/config/sensor_kit_calibration.yaml` | Livox poses |
| `autobus_sensor_kit_description/package.xml` | depend `livox_description` |
| `tools/measure_lidar_rates.py` | New: Hz/point-count measurement |
| `LIDAR_TROUBLESHOOTING.md`, `LIDAR_INTEGRATION_REPORT.md` | New: documentation |

**Repo `src/param/autobus_individual_params`:** `config/default/autobus_sensor_kit/sensor_kit_calibration.yaml` — Livox poses (must match the description copy)

**Main repo:** `patches/0002-fix-autoware_livox_tag_filter-default-ignore_tags-to-empty.patch` (new)

**`src/universe/autoware_universe` (upstream clone):** `livox_tag_filter_node.cpp` — carried via patch 0002

**Not from this work, but already modified before it** (do not commit along without review):
- `autoware_universe/system/autoware_system_monitor/include/...` — 8 files
- `livox_ros_driver2`: `CMakeLists.txt`, `config/MID360_config.json`, `launch_ROS2/*`, `launch/`

**Outside the repos:**
- VLP-16 device setting: rpm 1198 → 600 (saved to flash)
- Livox IPs: .202/.203 (set by the user via Livox Viewer)

---

## 8. Common commands

```bash
# Build (needs CMAKE_PREFIX_PATH if the SDK is in ~/.local)
colcon build --symlink-install --cmake-args -DCMAKE_PREFIX_PATH=$HOME/.local -DCMAKE_BUILD_TYPE=Release \
  --packages-up-to autobus_sensor_kit_launch autobus_sensor_kit_description autobus_individual_params autoware_livox_tag_filter

# Apply the patch on a fresh autoware_universe clone
git -C src/universe/autoware_universe apply ../../../patches/0002-fix-autoware_livox_tag_filter-default-ignore_tags-to-empty.patch

# LiDAR-only test
ros2 launch autobus_sensor_kit_launch lidar_bringup_test.launch.xml
python3 src/sensor_kit/autobus_sensor_kit_launch/tools/measure_lidar_rates.py 10

# Full Autoware (does not command the vehicle)
ros2 launch autobus_autoware_launch autoware.launch.xml map_path:=$HOME/autoware_map/zoneA_map \
  vehicle_model:=autobus_vehicle sensor_model:=autobus_sensor_kit launch_vehicle_interface:=false

# Hardware checks
curl http://192.168.1.201/cgi/settings.json                                          # Velodyne
~/Livox-SDK2/build/samples/livox_lidar_info_get/livox_lidar_info_get <config.json>   # Livox (stop the driver first)
awk 'NR>1{split($2,a,":"); print a[2],$5,$NF}' /proc/net/udp | grep -E "DBED|DB89"   # is Livox data arriving?
journalctl -k | grep -i xid                                                          # GPU
```

---

## 9. Open items

1. Close Livox Viewer on `192.168.1.199` and run again to confirm/close P13.
2. Re-measure the rear-left Livox height and measure the real y offset of both units; update the YAML and JSON together.
3. Check in RViz that walls/ground from all three LiDARs overlap and vehicle-body points are removed.
4. Calibrate properly per the manual (install TIER IV CalibrationTools → mapping-based lidar-lidar).
5. Reboot to recover the GPU, then run full Autoware again.
6. Check the NUC's RMW matches the laptop.
7. Commit per repo (sensor kit, individual_params, main repo) on a new branch.
