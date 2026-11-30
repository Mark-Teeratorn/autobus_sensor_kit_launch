# Lidar bring-up & troubleshooting (autobus)

Written for whoever (human or AI) brings this lidar stack up on a new machine.
Every item below was hit for real and verified by measurement, not guessed.

## Setup this applies to

| Sensor | IP | Notes |
| --- | --- | --- |
| VLP-16 "top" (mounted front) | 192.168.1.201 | must run at 600 RPM (10 Hz) |
| Livox Mid-360 rear_left | 192.168.1.202 | sn 47MCN950031095 |
| Livox Mid-360 rear_right | 192.168.1.203 | sn 47MCN8F0031062 |
| Host (runs drivers) | 192.168.1.100 | single NIC, all sensors via one MikroTik switch |

Pipeline: each lidar → `<ns>/pointcloud_before_sync` → `concatenate_data` →
`/sensing/lidar/concatenated/pointcloud` (consumed by localization + perception).

- Velodyne: nebula (`velodyne_VLP16.launch.xml`) → crop self/mirror → distortion → ring outlier.
- Livox: ONE `livox_ros_driver2` for both units (`livox_mid360.launch.xml`,
  `config/livox_mid360_config.json`, `multi_topic=1`) → `autoware_livox_tag_filter`
  → crop self/mirror (`livox_preprocessor.launch.py`).

## Bring-up checklist on a new machine

0. Apply the repo patches to upstream checkouts (`patches/`, see P2), then build.
1. Livox SDK2 built and installed. If installed under `~/.local`, build with
   `colcon build --symlink-install --cmake-args -DCMAKE_PREFIX_PATH=$HOME/.local ...`
2. Host NIC on 192.168.1.x and equal to `host_net_info` in `livox_mid360_config.json`
   (currently 192.168.1.100). Change the JSON if the new machine has another IP.
3. Nothing else on the LAN may run Livox Viewer or another Livox driver (see P8).
4. Run `ros2 launch autobus_sensor_kit_launch lidar_bringup_test.launch.xml`
5. Measure: `python3 src/sensor_kit/autobus_sensor_kit_launch/tools/measure_lidar_rates.py 10`
   Expected: all three `pointcloud_before_sync` ≈ 10 Hz (VLP ~27k pts, each Mid-360 ~20k),
   concatenated ≈ 10 Hz with ≈ the sum of the points.
6. RViz, Fixed Frame `base_link`, Reliability `Best Effort`, one color per cloud:
   walls/ground seen by different lidars must overlap.

## Problems hit, root cause, fix

**P1 — `livox_ros_driver2` fails to build: `Could not find LIVOX_LIDAR_SDK_LIBRARY`**
Cause: `find_library(... /usr/local/lib)` in its CMakeLists; SDK was installed in
`~/.local/lib`, which is not on CMake's search path. Many other packages then show
as "aborted" — that is only the cascade, not separate bugs.
Fix: `--cmake-args -DCMAKE_PREFIX_PATH=$HOME/.local` (or install the SDK to /usr/local).

**P2 — `autoware_livox_tag_filter` dies: `parameter 'ignore_tags': No parameter value set`**
Cause: upstream param file has `ignore_tags: []`; an empty YAML list has no type, and
the node declared the parameter with no default.
Fix: `livox_tag_filter_node.cpp` declares it with default `{}`, and our launch does
not load the upstream param file. `autoware_universe` is a plain upstream clone, so on
a fresh checkout apply the fix from the main repo:
`git -C src/universe/autoware_universe apply ../../../patches/0002-fix-autoware_livox_tag_filter-default-ignore_tags-to-empty.patch` Do not try `type="list_of_int"`
with `value="[]"` in XML — launch_ros rejects it.

**P3 — Livox: `Init lds lidar fail!`, or one Livox has 0 Hz / drops out at random**
Cause: running one driver process per lidar. The Livox SDK discovers and claims
EVERY Mid-360 on the LAN regardless of `lidar_configs`, so two processes fight over
both units (and with equal host ports the second one cannot even bind).
Fix: one driver for all units — driver README item 3. Separate drivers are only for
hosts with one NIC per lidar (README item 4).

**P4 — concatenated output at exactly 5 Hz; log `already exists in the collector`**
Cause: `matching_strategy: advanced` with zero offsets, but the lidars are not
hardware time-synced, so clouds never fall into the same collector and every collector
waits the full `timeout_sec` (0.2 s → 5 Hz).
Fix: `matching_strategy: naive` (per `autoware_pointcloud_preprocessor/docs/concatenate-data.md`:
"If the user does not synchronize the point clouds, please set matching_strategy.type to naive").

**P5 — concatenated output 0 Hz; log `Reset the oldest collector ... limit of (3)`**
Cause: VLP-16 spinning at ~1200 RPM (20 Hz) while an input was missing: new
collectors every 50 ms hit the limit of 3 before the 0.2 s timeout and got discarded.
Fix: set the VLP-16 to 600 RPM on the device:
`curl -X POST --data "rpm=600" http://192.168.1.201/cgi/setting && curl -X POST --data "submit" http://192.168.1.201/cgi/save`
Check: `curl http://192.168.1.201/cgi/settings.json`.
**Never** set `setup_sensor=true` to do this: nebula would also write `host_ip`
(0.0.0.0 in our launch) into the sensor's data destination (255.255.255.255) and the
Velodyne stream stops.

**P6 — Livox points in the wrong place (below ground, tilted, not overlapping the VLP)**
Cause: wrong mount pose. The driver can stamp only one frame_id, so it applies each
unit's `extrinsic_parameter` itself and publishes in `sensor_kit_base_link`.
JSON units: x/y/z **integer mm**, roll/pitch/yaw **degrees**, rotation Rz·Ry·Rx
(same as URDF RPY). The same pose also lives in `sensor_kit_calibration.yaml`
(meters/radians, used for TF) — **keep both in sync**. The URDF macro adds a 0.0377 m
scan offset along the mount's own z; Mid-360s here are mounted upside down
(roll 180°, yaw 180° = +X rearward), so the mount sits 0.0377 m above the sensor frame.
Current values are tape measurements, not a calibration result; refine per
`autoware-documentation/.../calibrating-sensors` (manual → mapping-based lidar-lidar).

**P7 — tests show no `/sensing` prefix, `concatenate_data` never loads, or TF frames missing**
Cause: launching `autobus_sensor_kit_launch sensing.launch.xml` alone. The `/sensing`
namespace and `pointcloud_container` come from `tier4_sensing_component`, TF from
`tier4_vehicle_launch` (robot_state_publisher). Use `lidar_bringup_test.launch.xml`
or the full `autoware.launch.xml`.

**P8 — Livox delivers the first frames, then silently stops (no errors)**
Diagnosis: `/proc/net/udp` shows rx_queue 0 and drops 0 on the driver's 56301/56201
ports → the lidar stopped sending to this host; the driver is not stuck.
Most likely cause: another host claimed the lidars — Livox Viewer on the Windows PC
(seen as 192.168.1.199) or a Livox driver on another machine. Close it, then restart
the driver. (Suspected, not yet confirmed at time of writing.)

**P9 — `ros2 topic hz` prints nothing or wrong numbers**
Under three large clouds the CLI often prints nothing within its window. Use
`tools/measure_lidar_rates.py`.

**P10 — CUDA nodes fail (`cudaErrorDevicesUnavailable`), traffic-light container segfaults**
Not a lidar problem. Kernel showed NVIDIA `Xid 31` / `Xid 154 Node Reboot Required`;
a minimal CUDA test failed too. Reboot. Check `journalctl -k | grep -i xid`.

**Unrelated, pre-existing:** `gyro_bias_estimator_node` crashes at startup (uninitialized
`angular_velocity_offset_x`). RMW must match across machines (laptop bashrc uses
`rmw_cyclonedds_cpp`; nodes on a machine with another RMW are invisible).

## Useful probes

- Livox identity/IP/host config (stop the driver first, it uses the same ports):
  `~/Livox-SDK2/build/samples/livox_lidar_info_get/livox_lidar_info_get <config.json>`
  Ping/ARP is not a reliable way to identify Livox units.
- Velodyne config: `curl http://192.168.1.201/cgi/settings.json`
- Is data reaching the driver? `awk 'NR>1{split($2,a,":"); print a[2],$5,$NF}' /proc/net/udp | grep -E "DBED|DB89"`
  (DBED = 56301 points, DB89 = 56201 status; columns: port, rx_queue, drops)
