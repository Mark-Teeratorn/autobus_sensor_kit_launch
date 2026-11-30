# Self/mirror crop for each Livox Mid-360, mirroring the crop_box_filter_self /
# crop_box_filter_mirror stages that nebula_node_container.launch.py runs for the
# Velodyne, so points hitting the vehicle body are removed per lidar before
# concatenation.

import os

from ament_index_python.packages import get_package_share_directory
import launch
from launch.actions import DeclareLaunchArgument
from launch.actions import OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import LoadComposableNodes
from launch_ros.descriptions import ComposableNode
import yaml

LIDARS = ["rear_left", "rear_right"]


def get_vehicle_info(context):
    # Same derivation as nebula_node_container.launch.py
    gp = context.launch_configurations.get("ros_params", {})
    if not gp:
        gp = dict(context.launch_configurations.get("global_params", {}))
    return {
        "min_x": -gp["rear_overhang"],
        "max_x": gp["front_overhang"] + gp["wheel_base"],
        "min_y": -(gp["wheel_tread"] / 2.0 + gp["right_overhang"]),
        "max_y": gp["wheel_tread"] / 2.0 + gp["left_overhang"],
        "min_z": 0.0,
        "max_z": gp["vehicle_height"],
    }


def get_vehicle_mirror_info(context):
    path = LaunchConfiguration("vehicle_mirror_param_file").perform(context)
    with open(path, "r") as f:
        p = yaml.safe_load(f)["/**"]["ros__parameters"]
    return {
        "min_x": p["min_longitudinal_offset"],
        "max_x": p["max_longitudinal_offset"],
        "min_y": p["min_lateral_offset"],
        "max_y": p["max_lateral_offset"],
        "min_z": p["min_height_offset"],
        "max_z": p["max_height_offset"],
    }


def launch_setup(context, *args, **kwargs):
    common_sensor_share_dir = get_package_share_directory("autobus_common_sensor_launch")
    with open(os.path.join(common_sensor_share_dir, "config", "crop_box_filter_node.param.yaml")) as f:
        crop_box_params = yaml.safe_load(f)["/**"]["ros__parameters"]

    base_frame = LaunchConfiguration("base_frame").perform(context)
    common = dict(crop_box_params)
    common.update({"input_frame": base_frame, "output_frame": base_frame, "negative": True})

    self_params = dict(common)
    self_params.update(get_vehicle_info(context))
    mirror_params = dict(common)
    mirror_params.update(get_vehicle_mirror_info(context))

    nodes = []
    for lidar in LIDARS:
        nodes.append(
            ComposableNode(
                package="autoware_pointcloud_preprocessor",
                plugin="autoware::pointcloud_preprocessor::CropBoxFilterComponent",
                name="crop_box_filter_self",
                namespace=lidar,
                remappings=[
                    ("input", "tag_filtered/pointcloud"),
                    ("output", "self_cropped/pointcloud"),
                ],
                parameters=[self_params],
            )
        )
        nodes.append(
            ComposableNode(
                package="autoware_pointcloud_preprocessor",
                plugin="autoware::pointcloud_preprocessor::CropBoxFilterComponent",
                name="crop_box_filter_mirror",
                namespace=lidar,
                remappings=[
                    ("input", "self_cropped/pointcloud"),
                    ("output", "pointcloud_before_sync"),
                ],
                parameters=[mirror_params],
            )
        )

    return [
        LoadComposableNodes(
            composable_node_descriptions=nodes,
            target_container=LaunchConfiguration("container_name"),
        )
    ]


def generate_launch_description():
    return launch.LaunchDescription(
        [
            DeclareLaunchArgument("base_frame", default_value="base_link"),
            DeclareLaunchArgument("container_name", default_value="pointcloud_container"),
            DeclareLaunchArgument("vehicle_mirror_param_file"),
            OpaqueFunction(function=launch_setup),
        ]
    )
