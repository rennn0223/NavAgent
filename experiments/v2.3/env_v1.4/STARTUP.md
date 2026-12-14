# Start commands and configuration around the v1.4 restart (user approval 2026-12-14 round 5, item 4)

`<IO>` is the runner protocol directory (a local scratch path, not recorded here). The model service (`qwen4-vllm`
container, 127.0.0.1:8001) is not touched by any of this.

## Before the restart (environment v1.3), as running since 2026-12-13

tmux `sim`:

    cd ~/NavAgent && env -i HOME=$HOME PATH=/usr/bin:/bin TERM=xterm \
      ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir <IO> --camera 480x640 2>&1 | tee <IO>/sim.log

tmux `nav`:

    cd ~/NavAgent && env -i HOME=$HOME PATH=/usr/bin:/bin TERM=xterm bash -c \
      'source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && \
       ros2 launch navagent/config/carter1_nav.launch.xml' 2>&1 | tee <IO>/nav.log

Configuration: `navagent/config/carter1_nav.launch.xml` (at commit 213a155) including the stock
`carter_navigation/launch/carter_navigation_robot.launch.xml` (SHA-256 4ed4a5df…, scan ±90°),
`navagent/config/nav2_carter1.yaml`, map `office_v1.3`, keepout `keepout_v1.1`.
Running-parameter export before the restart: `nav2_params_v1.3_pre_restart.json` (fingerprint and comparison only).

## After the restart (environment v1.4)

tmux `sim` (adds `--contacts`):

    cd ~/NavAgent && env -i HOME=$HOME PATH=/usr/bin:/bin TERM=xterm \
      ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir <IO> --camera 480x640 --contacts 2>&1 | tee <IO>/sim.log

tmux `nav` (same command; `carter1_nav.launch.xml` now defaults to `robot_launch:=carter1_robot_v1.4.launch.xml`, scan ±180°):

    cd ~/NavAgent && env -i HOME=$HOME PATH=/usr/bin:/bin TERM=xterm bash -c \
      'source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && \
       ros2 launch navagent/config/carter1_nav.launch.xml' 2>&1 | tee <IO>/nav.log

Back to v1.3 Nav2: `ros2 launch navagent/config/carter1_nav.launch.xml robot_launch:=$(ros2 pkg prefix carter_navigation)/share/carter_navigation/launch/carter_navigation_robot.launch.xml`.
