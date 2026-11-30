"""Print rate and point count of each lidar pre-sync topic and the concatenated cloud.

`ros2 topic hz` often prints nothing under full lidar load; use this instead:
    python3 tools/measure_lidar_rates.py [seconds]
"""
import sys
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2

TOPICS = [
    "/sensing/lidar/top/pointcloud_before_sync",
    "/sensing/lidar/rear_left/pointcloud_before_sync",
    "/sensing/lidar/rear_right/pointcloud_before_sync",
    "/sensing/lidar/concatenated/pointcloud",
]
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0


def main():
    rclpy.init()
    node = rclpy.create_node("cloud_rate_probe")
    stats = {t: {"n": 0, "pts": 0, "first": None, "last": None} for t in TOPICS}

    def make_cb(topic):
        def cb(msg):
            s = stats[topic]
            now = time.monotonic()
            if s["first"] is None:
                s["first"] = now
            s["last"] = now
            s["n"] += 1
            s["pts"] = msg.width * msg.height
        return cb

    for t in TOPICS:
        node.create_subscription(PointCloud2, t, make_cb(t), qos_profile_sensor_data)

    end = time.monotonic() + DURATION
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)

    for t, s in stats.items():
        if s["n"] > 1:
            rate = (s["n"] - 1) / (s["last"] - s["first"])
            print(f"{t}: {rate:5.2f} Hz, msgs={s['n']}, last_points={s['pts']}")
        else:
            print(f"{t}: NO DATA (msgs={s['n']})")
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
