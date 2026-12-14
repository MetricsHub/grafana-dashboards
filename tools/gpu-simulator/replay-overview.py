"""Replay the NVIDIA GPUs Overview queries with Python 3 and promtool from Prometheus 3.

Run python tools/gpu-simulator/replay-overview.py [--promtool PATH].
The samples represent the metrics published by the MetricsHub connector.
"""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile


OVERVIEW = Path(__file__).resolve().parents[2] / "src/dashboards/Nvidia/NVIDIA GPUs Overview (MetricsHub).json"


def query(panels, panel_id, ref_id="A"):
    queries = panels[f"panel-{panel_id}"]["spec"]["data"]["spec"]["queries"]
    return next(q["spec"]["query"]["spec"] for q in queries if q["spec"]["refId"] == ref_id)


def check(target, *samples, host=".*"):
    expr = target["expr"].replace("$__range", "10m").replace("$__rate_interval", "10m")
    expr = expr.replace("$host_name", host).replace("$gpu_model", ".*")
    return {"expr": expr, "eval_time": "10m", "exp_samples": list(samples)}


def sample(labels, value):
    return {"labels": "{" + labels + "}", "value": value}


def mig_replay(panels):
    # Two instances report the fixture's 4 and 6 XIDs and mirror one board timer. No parent row.
    card = 'host_name="gpu-host",hw_gpu_index="2",hw_gpu_model="A100"'
    reason = 'hw_gpu_throttle_reason="hardware-thermal"'
    series = []
    for instance, counts in [("13", "0 0 0 4+0x7"), ("5", "0 0 0 0 0 0 6+0x4")]:
        labels = (
            f'{card},connector_id="NvidiaDCGMExporter",'
            f'hw_gpu_nvidia_mig_instance_id="{instance}",id="gpu-2-mig-{instance}"'
        )
        series.append({
            "series": f'hw_status{{{labels},hw_type="gpu",state="present"}}',
            "values": "1+0x10",
        })
        series.append({
            "series": f'hw_errors_total{{{labels},hw_type="gpu",hw_error_type="xid"}}',
            "values": counts,
        })
        series.append({
            "series": f"hw_gpu_throttle_time_seconds_total{{{labels},{reason}}}",
            "values": "0+30x10",
        })

    def detail(instance, value):
        return sample(f'{card},hw_gpu_nvidia_mig_instance_id="{instance}",id="gpu-host/gpu-2-mig-{instance}"', value)

    # All five GPU Errors columns must join on one card, even with only XID errors.
    card_row = f'{card},id="gpu-host/2/A100"'
    columns = {"Uncorrected": 0, "Corrected": 0, "XID": 10, "NVLink": 0, "PCIe": 0}
    table_checks = [
        check(query(panels, 87, ref_id), sample(card_row, value))
        for ref_id, value in columns.items()
    ]
    return {
        "name": "Instance-only MIG card in the Overview and its inventory",
        "interval": "1m",
        "input_series": series,
        "promql_expr_test": [
            *table_checks,
            check(query(panels, 77), sample('host_name="gpu-host"', 1)),  # XIDs per minute
            check(query(panels, 62, "XID"), detail("13", 4), detail("5", 6)),
            check(query(panels, 57), sample("", 1)),  # Throttled physical GPUs
            check(query(panels, 78), sample(reason, 0.5)),  # 300 of 600 seconds
            check(query(panels, 62, "Throttled"), detail("13", 300), detail("5", 300)),
        ],
    }


def mig_replacement_replay(panels):
    # The board timer advances only between the old instance's last sample and its replacement's first.
    series = []
    for instance, values in [("13", "0+0x4 stale"), ("5", "_x5 60+0x5")]:
        labels = (
            'host_name="gpu-host",hw_gpu_index="2",hw_gpu_model="A100",connector_id="NvidiaDCGMExporter",'
            f'hw_gpu_nvidia_mig_instance_id="{instance}",id="gpu-2-mig-{instance}",'
            'hw_gpu_throttle_reason="hardware-thermal"'
        )
        series.append({"series": f"hw_gpu_throttle_time_seconds_total{{{labels}}}", "values": values})
    return {
        "name": "Throttle event during a MIG instance replacement",
        "interval": "1m",
        "input_series": series,
        "promql_expr_test": [check(query(panels, 57), sample("", 1))],
    }


def carbon_replay(panels):
    target = query(panels, 84)
    if not target["instant"] or target["range"]:
        raise ValueError("A rolling CO2 query can keep an earlier value when the selected period has no PUE")

    # Both sites consume 1 kWh in the second half. Only east has PUE in the window.
    series = []
    for site in ("east", "west"):
        labels = f'site="{site}",host_name="{site}",hw_gpu_index="0",hw_gpu_model="A100"'
        series.append({
            "series": f'hw_energy_joules_total{{{labels},connector_id="NvidiaDCGMExporter",hw_type="gpu"}}',
            "values": "0+0x5 3600000+0x4",
        })
        series.append({
            "series": f'hw_site_carbon_intensity_grams{{site="{site}"}}',
            "values": "100+0x5 900+0x4",
        })
    series.append({"series": 'hw_site_pue_ratio{site="east"}', "values": "1+0x10"})
    series.append({"series": 'hw_site_pue_ratio{site="west"}', "values": "1 _x10"})
    return {
        "name": "Site averages over the selected period and missing PUE",
        "interval": "1m",
        "input_series": series,
        "promql_expr_test": [
            check(target, sample("", 0.5)),  # 1 kWh at 500 g/kWh, in kg
            check(target, host="west"),
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--promtool", default="promtool", help="Path to the Prometheus promtool executable")
    args = parser.parse_args()
    panels = json.loads(OVERVIEW.read_bytes())["spec"]["elements"]
    tests = [mig_replay(panels), mig_replacement_replay(panels), carbon_replay(panels)]
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yml", delete=False) as test_file:
        json.dump({"tests": tests}, test_file)
    try:
        return subprocess.run([args.promtool, "test", "rules", test_file.name]).returncode
    finally:
        Path(test_file.name).unlink()


if __name__ == "__main__":
    raise SystemExit(main())
