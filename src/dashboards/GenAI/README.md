# LLM Inference Dashboards

Slow responses, growing queues, GPUs sitting idle. Start with the fleet, then follow the problem to the server.

See which models handle the traffic, which servers keep requests waiting, and how much electricity the GPUs use. Spot bottlenecks, compare performance, and track the electricity cost of generating tokens.

## Two dashboards, one workflow

- **[LLM Inference Overview (MetricsHub)](llm-inference-overview.md):** start here for the whole fleet. Find current issues, compare models and servers, and follow traffic, response times, queues and energy efficiency.
- **[LLM Inference Server (MetricsHub)](llm-inference-server.md):** click through when a server needs attention. Inspect its request timings, cache usage and queues, compare its engines, and check its GPUs and electricity use.

## Prerequisites

- **Grafana 13.0.1 or later.**
- **MetricsHub Enterprise 3.9.09 or later**, with the vLLM connector (and NvidiaDCGMExporter for the GPU panels).
- **vLLM 0.27.1 or later**, with its `/metrics` endpoint reachable from MetricsHub. Refused requests need vLLM 0.32.0 or later: an older server does not count them, so its Requests Refused and Admission Rejections panels stay empty and its refused requests are never a problem.
- **Prometheus** receiving the MetricsHub metrics, with a Prometheus data source configured in Grafana.

**`gpuUuids` and electricity pricing are optional.** Requests, tokens and response times work without them. They're worth adding for a fuller picture:

- **`gpuUuids`** links the vLLM connector's server metrics to GPU readings from the NvidiaDCGMExporter connector, enabling energy and efficiency calculations.
- **Electricity price and PUE** turn that energy into running costs, including cost per million output tokens. Compare electricity costs across models and servers.

## Getting started

### 1. Configure vLLM monitoring

Add one resource per vLLM endpoint to the **MetricsHub configuration file** (`metricshub.yaml`).

**`gpuUuids` is optional.** vLLM does not report which GPUs it uses. MetricsHub's **vLLM connector** uses this list to publish a `gen_ai.server.gpu.count` metric for each listed GPU, carrying its `hw.gpu.uuid` alongside the server's host, port and model.

The **NvidiaDCGMExporter connector** collects GPU power and utilization with the same `hw.gpu.uuid` attribute. The dashboards match this UUID (`hw_gpu_uuid` in Prometheus) across both connectors to associate each vLLM server with its GPUs. This enables power, energy and efficiency calculations; site pricing and PUE add electricity costs. Requests, tokens, response times and queues remain available without `gpuUuids`.

This example monitors `http://gpu01:8000/metrics` and includes the optional GPU mapping:

```yaml
resources:
  gpu01-vllm:
    attributes:
      host.name: gpu01
      host.type: linux
    protocols:
      http:
        https: false
        port: 8000
    additionalConnectors:
      vLLM:
        uses: vLLM
        variables:
          # Optional: UUIDs of the GPUs used by this vLLM server
          gpuUuids: GPU-1a2b3c4d-0000-0000-0000-000000000001, GPU-1a2b3c4d-0000-0000-0000-000000000002
```

Replace the example host and port with the vLLM endpoint's address and port. To add GPU data, run `nvidia-smi -L` on the GPU host and replace the example UUIDs with those assigned to this server, separated by commas. Update the list whenever that assignment changes. To skip GPU mapping, omit the `variables` block.

For GPU data, run NVIDIA DCGM Exporter and configure a **separate MetricsHub resource** to monitor it with [NvidiaDCGMExporter](https://www.metricshub.com/docs/latest/connectors/nvidiadcgmexporter). Per-server power and efficiency figures require all listed GPUs to report power and none to be shared with another configured server.

### 2. Add electricity costs (optional)

Set the site name, electricity price and Power Usage Effectiveness (PUE), which accounts for cooling and other facility overhead. For a single site, add these at the root of `metricshub.yaml`, alongside `resources`:

```yaml
attributes:
  site: my-datacenter
metrics:
  hw.site.electricity_cost: 0.12 # USD per kWh; replace with the site's tariff
  hw.site.pue: 1.8             # Replace with the site's PUE
```

Apply the settings to the resources monitoring the GPUs. For multiple sites, configure each resource group separately. See [MetricsHub sustainability settings](https://www.metricshub.com/docs/latest/configuration/sustainability-settings).

The dashboards show **GPU electricity costs**, including PUE. Hardware purchase and other operating costs are excluded.

### 3. Send the metrics to Prometheus

Configure Prometheus to scrape the MetricsHub OpenTelemetry Collector's Prometheus endpoint. Keep the exporter's default metric naming and enable `resource_to_telemetry_conversion.enabled` so resource attributes become labels. See the repository's [data source requirements](../../../README.md#data-source).

### 4. Import both dashboards

In Grafana, select **Dashboards > New > Import dashboard**, upload each JSON file, and select the Prometheus data source containing the MetricsHub metrics:

- [LLM Inference Overview (MetricsHub).json](LLM%20Inference%20Overview%20%28MetricsHub%29.json)
- [LLM Inference Server (MetricsHub).json](LLM%20Inference%20Server%20%28MetricsHub%29.json)

Keep their original dashboard UIDs so the links between them work. See [Grafana's import instructions](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/import-dashboards/).

## Take a first look

Open **Overview**, select a time range, and use **Model** to focus on a workload. **Current Issues** appears when problems are detected. Click a server row to investigate. When GPU UUIDs are configured, **GPUs of This Server** should show readings alongside them; a UUID alone means the GPU mapping or collection needs checking.

To estimate an equivalent API bill, enter **API Input Price** and **API Output Price** in USD per million tokens. The editable defaults are **$0.60 for input** and **$0.80 for output**. The same prices apply to every selected model; selecting a single model is optional. Leave either box empty to disable the estimate. The API estimate can cover more servers than the energy figures, so check **Output Covered by Power Data** before comparing costs.
