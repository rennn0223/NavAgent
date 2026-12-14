"""Running Nav2 parameters: export, fingerprint, and comparison with the parameter file (user request 2026-12-14
round 3, item 1).

- ``export(node)`` reads every parameter of every node under the namespace through the parameter services
  (list_parameters / get_parameters) with one rclpy node; ``ros2 param dump`` needs ~11 s per node.
- ``fingerprint(snapshot)`` is the SHA-256 of the canonical JSON; the runners record it in the manifest
  (``nav2_params``) before the first episode.
- ``compare(snapshot, yaml_dict, ns)`` lists, for every parameter the file sets, whether the running value
  differs; parameters only in the running nodes (defaults, launch arguments) are counted, not listed.

The pure functions are stdlib only and tested without ROS. CLI (ROS environment):

    python3 experiments/nav2_agent/nav2_params.py OUT.json [--compare navagent/config/nav2_carter1.yaml]
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

NS = "carter1"
# nodes whose parameters are not Nav2 configuration (TF listeners created by the nodes themselves)
SKIP_PREFIXES = ("transform_listener_impl",)
UNREADABLE = "<unreadable>"   # declared without a value: get_parameters returns nothing for it


def canonical(snapshot: dict) -> str:
    return json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(snapshot: dict) -> str:
    return hashlib.sha256(canonical(snapshot).encode()).hexdigest()


def flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(flatten(v, key))
        else:
            out[key] = v
    return out


def file_params(yaml_dict: dict) -> dict:
    """{node_name: {param: value}} from a Nav2 parameter file (top level = node name, then ros__parameters).

    Nested node names (``local_costmap: local_costmap: ros__parameters``) become ``local_costmap/local_costmap``."""
    out = {}

    def walk(d, path):
        for k, v in d.items():
            if k == "ros__parameters" and isinstance(v, dict):
                out["/".join(path)] = flatten(v)
            elif isinstance(v, dict):
                walk(v, path + [k])
    walk(yaml_dict, [])
    return out


def same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b and type(a) is type(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, str) and isinstance(b, str):
        return a.replace(" ", "") == b.replace(" ", "")   # footprint strings differ only in spacing
    return a == b


def compare(snapshot: dict, yaml_dict: dict, ns: str = NS) -> dict:
    """Per node in the file: parameters whose running value differs, parameters set in the file but absent at run
    time, and how many running parameters the file does not set."""
    filep = file_params(yaml_dict)
    report = {"nodes_in_file_not_running": [], "nodes": {}}
    for node, params in sorted(filep.items()):
        live = snapshot.get(f"/{ns}/{node}")
        if live is None:
            report["nodes_in_file_not_running"].append(node)
            continue
        diff = [{"param": k, "file": v, "running": live[k]} for k, v in sorted(params.items()) if k in live and not same(v, live[k])]
        missing = sorted(k for k in params if k not in live)
        report["nodes"][node] = {"set_in_file": len(params), "differ": diff, "in_file_not_running": missing,
                                 "running_not_in_file": len([k for k in live if k not in params])}
    report["running_nodes_not_in_file"] = sorted(n for n in snapshot if n[len(ns) + 2:] not in filep)
    return report


def _value(pv):
    """rcl_interfaces/ParameterValue -> Python value."""
    t = pv.type
    return {1: lambda: pv.bool_value, 2: lambda: pv.integer_value, 3: lambda: pv.double_value,
            4: lambda: pv.string_value, 5: lambda: list(pv.byte_array_value), 6: lambda: list(pv.bool_array_value),
            7: lambda: list(pv.integer_array_value), 8: lambda: list(pv.double_array_value),
            9: lambda: list(pv.string_array_value)}.get(t, lambda: None)()


def export(ns: str = NS, timeout: float = 5.0) -> dict:
    """{"/ns/node": {param: value}} for every running node under /ns (except SKIP_PREFIXES).

    Uses its own short-lived rclpy node (rclpy must already be initialised), so it does not touch the runner's."""
    import time
    import rclpy
    from rcl_interfaces.srv import GetParameters, ListParameters
    node = rclpy.create_node(f"navagent_param_export_{int(time.time() * 1000) % 100000}")
    try:
        t0, last, stable = time.monotonic(), -1, 0
        while time.monotonic() - t0 < 4 * timeout:      # discovery: wait until the /ns node list stops growing
            n = sum(1 for _, n_ns in node.get_node_names_and_namespaces() if n_ns.startswith(f"/{ns}"))
            stable = stable + 1 if n == last and n > 0 else 0
            if stable >= 4:            # unchanged for 2 s
                break
            last = n
            time.sleep(0.5)
        def call(cli, req):
            if not cli.wait_for_service(timeout_sec=timeout):
                return None
            fut = cli.call_async(req)
            rclpy.spin_until_future_complete(node, fut, timeout_sec=timeout)
            return fut.result() if fut.done() else None
        services = {name for name, _ in node.get_service_names_and_types()}
        names = sorted({f"{n_ns.rstrip('/')}/{n}" for n, n_ns in node.get_node_names_and_namespaces()
                        if (n_ns.rstrip("/") + "/").startswith(f"/{ns}/") and not n.startswith(SKIP_PREFIXES)})
        if not names:
            raise RuntimeError(f"no nodes under /{ns} discovered")
        out = {}
        for full in names:
            if f"{full}/list_parameters" not in services:
                continue               # simulator bridge nodes have no parameter services
            lc = node.create_client(ListParameters, f"{full}/list_parameters")
            gc = node.create_client(GetParameters, f"{full}/get_parameters")
            for _ in range(3):         # a reply with fewer values than names was seen once: retry
                lr = call(lc, ListParameters.Request())
                if lr is None:
                    res = {"__error__": "list_parameters timeout"}
                    continue
                req = GetParameters.Request()
                req.names = sorted(lr.result.names)
                gr = call(gc, req)
                if gr is None:
                    res = {"__error__": "get_parameters timeout"}
                    continue
                if len(gr.values) == len(req.names):
                    res = {k: _value(v) for k, v in zip(req.names, gr.values)}
                    break
                # declared parameters without a value (e.g. collision_monitor FootprintApproach.points) make the
                # whole batch come back empty: read one by one, mark those as unreadable
                res = {}
                for k in req.names:
                    one = GetParameters.Request()
                    one.names = [k]
                    r1 = call(gc, one)
                    res[k] = _value(r1.values[0]) if r1 is not None and len(r1.values) == 1 else UNREADABLE
                break
            out[full] = res
            node.destroy_client(lc)
            node.destroy_client(gc)
        return out
    finally:
        node.destroy_node()


def main(argv):
    import rclpy
    rclpy.init()
    try:
        snap = export()
    finally:
        rclpy.shutdown()
    out = {"fingerprint": fingerprint(snap), "nodes": len(snap), "snapshot": snap}
    if "--compare" in argv:
        import yaml
        f = argv[argv.index("--compare") + 1]
        out["compare"] = {"file": f, **compare(snap, yaml.safe_load(Path(f).read_text()))}
    Path(argv[0]).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print("fingerprint", out["fingerprint"], "nodes", out["nodes"])


if __name__ == "__main__":
    main(sys.argv[1:])
