<!--
ROS 2 distribution: Jazzy (SPEC D1)
Retrieved: 2026-12-03, from the documentation sources on GitHub (docs.ros.org blocks automated access):
  ros2/ros2_documentation, branch jazzy, commit d8072932fc69d0bfbb141f370d19ea1253501955
  ros-navigation/docs.nav2.org, commit 9ca9a28ae7019f254f4268c0e3a193821f3bc041
Published pages:
  https://docs.ros.org/en/jazzy/Concepts/Basic/About-Command-Line-Tools.html
  https://docs.ros.org/en/jazzy/Concepts/Basic/Interfaces-Topics-Services-Actions.html
  https://docs.ros.org/en/jazzy/Concepts/Basic/About-Actions.html
  https://docs.ros.org/en/jazzy/Tutorials/Beginner-CLI-Tools/Understanding-ROS2-Actions/Understanding-ROS2-Actions.html
  https://docs.ros.org/en/jazzy/Tutorials/Beginner-CLI-Tools/Understanding-ROS2-Topics/Understanding-ROS2-Topics.html
  https://docs.ros.org/en/jazzy/Concepts/Intermediate/About-Tf2.html
  https://docs.nav2.org/getting_started/navigation_concepts/ros2.html
  https://docs.nav2.org/getting_started/navigation_concepts/state_estimation.html
  https://docs.nav2.org/getting_started/navigation_concepts/navigation_servers.html
  https://docs.nav2.org/tutorials/plugin_tutorials/writing_new_controller_plugin/writing_new_controller_plugin.html
Body characters (after this comment): 2068
-->
This file is general ROS 2 (Jazzy) and Nav2 background knowledge. It contains no facts about the current environment and must not override the supplied tool registry or environment.

## Observing is not controlling
ROS 2 command-line introspection tools list or display what a running system contains, such as nodes and topics, without changing it. Topics are one-way publish/subscribe data streams. An action, in contrast, is a request that asks another node to carry out a long-running task. Reading information and commanding the robot are different kinds of requests.

## Where the robot is versus how navigation is going
tf2 keeps track of coordinate frames over time and can answer questions such as the current pose of the base frame in the map frame. Under the REP 105 convention used by Nav2, the robot's pose in the map comes from the map -> odom -> base_link chain: a localization system provides map -> odom and odometry provides odom -> base_link. The status of a navigation goal is separate information: it reports the state of the goal, such as accepted, succeeded, aborted, or canceled, not the robot's coordinates.

## Sending a goal is not reaching it
An action client sends a goal, the action server acknowledges it, sends feedback while it works, and finally returns a result. Nav2 receives navigation requests through the NavigateToPose action, with feedback such as the distance to the goal and a result indicating success. An accepted goal only means the server has started working on it; arrival is known only from the final result or goal status, and the goal may still be aborted by the server or canceled by the client.

## Navigating to a goal is not velocity control
Navigating to a goal pose is a high-level task: Nav2 plans a path, and its controller server computes velocity commands for the base to follow that path. Commanding linear and angular velocities directly, or moving by a relative distance or angle, is lower-level control that does not specify a goal pose in the map. One kind of request is not a substitute for the other.
