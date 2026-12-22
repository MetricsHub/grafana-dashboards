# LLM Inference Server (MetricsHub)

Slow answers, growing queues, idle GPUs. The **LLM Inference Server** dashboard takes a closer look at one vLLM server to show where work slows down and how well its GPUs are used.

Open it from a server link in **LLM Inference Overview**, or choose **Host** and **Port** at the top. Use it to investigate problems, spot capacity limits and track the electricity cost of the work produced.

The dashboard covers:

- **Health:** the model being served, configured GPUs, monitoring status and current problems.
- **Activity and responsiveness:** requests, tokens and where requests spend their time.
- **Efficiency:** GPU activity, power, energy and electricity costs, with an estimated comparison against a paid AI service.
- **Saturation:** queues, cache use and requests interrupted to free cache space.
- **Engines:** the workers that process requests inside the server. Compare them to spot uneven workloads or queues.

The **Engine** filter focuses on selected workers. Server health, efficiency and admission rejections still cover the whole server.

Links at the top return to **LLM Inference Overview** or open the host's GPU, system performance and hardware health dashboards.

## Server

Start here to check the server's setup and health. The top tiles show its AI model, number of engines, configured GPUs and GPU model.

- **Last Collect** shows when metrics last arrived. **Connector** reports the monitoring status of this server. Older agents share it between the servers of one host, so a failure may concern another endpoint.
- **KV Cache Capacity** shows the total cache space for active requests, measured in tokens across all engines.

## Current Issues

This row appears below **Server** only while current problems are detected.

- **Problems** lists current issues, most serious first. **Critical** means the server has stopped reporting for 5 minutes. **Warning** counts the warnings listed.
- **Requests Refused** counts requests turned away because the server was full, over the selected period.

## At a Glance

Check whether the server is keeping up. This row brings together current problems, output rate, active and queued requests, cache reuse and response times.

- **Issues** counts current problems across the whole server. See **Current Issues** for details.
- **Output Tokens per Second** and **Requests per Second** show the rate of generated tokens and finished requests.
- **Running** and **Waiting** show requests being processed and those queued. A queue that keeps growing deserves attention.
- **Time to First Token** shows the average wait before an answer starts. **Request Time** shows the average duration of a finished request. Both are measured from arrival at the server.
- **Cache Hit Ratio** shows the share of input tokens reused from cache, avoiding repeated work.

Rates, cache hit ratio and response times cover the last 5 minutes. Running and Waiting show current readings. All panels except **Issues** follow the **Engine** filter.

## Efficiency

See how much output the server gets from its GPUs and what that electricity costs. Compare similar workloads to spot changes in efficiency.

- **Output Tokens per kWh** measures energy efficiency: higher means more output for the same energy. **Cost per Million Output Tokens** shows the electricity cost of that output.
- **Output Tokens per Second Against GPU Utilization** shows the generation rate alongside how busy the GPUs are.
- **GPUs of This Server** shows utilization, memory use, temperature and power for each configured card. Click a row to investigate that GPU.
- **Equivalent API Cost** estimates what a paid AI service would charge for the same input and output tokens. Editable defaults are **$0.60 for input** and **$0.80 for output**, per million tokens. Compare it with **Energy Cost**, which covers electricity only; hardware and hosting also cost money.

**Power** shows current draw. Energy, costs and tokens per kWh cover the selected period. This row covers all engines, regardless of the **Engine** filter.

## Tokens

Follow the text the server reads (**input tokens**) and generates (**output tokens**). Spot changes in workload, drops in output and how much work caching saves.

- **Input Tokens** and **Output Tokens** show totals over the selected period.
- **Output Tokens per Second** shows the combined output rate across requests, rather than the speed of a single answer.
- **Input Tokens per Second by Cache State** splits input into **Computed** and **From Cache**. Cached input reuses earlier work.
- **Cache Hit Ratio** tracks reuse. **Every Cache** covers all input caching; **Prefix Cache** focuses on repeated prompt text found in the server's own cache.

Falling output with a growing **Waiting** queue can signal a slowdown. More **Computed** input and less cache reuse mean more input work, which can delay the start of answers. Check **Time to First Token** for the impact. A dip with an empty queue may simply mean less demand.

## Responsiveness

See how quickly answers start and how smoothly they continue. This row helps locate delays, from waiting in the queue to generating the answer.

- **Time to First Token** shows the average wait before an answer starts, measured from arrival at the server.
- **Time Between Outputs** shows the average gap between successive engine outputs for a request. One output can contain several tokens.
- **Request Time by Phase** splits completed-request time into **Queue** (waiting for a slot), **Prefill** (processing the prompt), **Decode** (generating the answer) and **Other** (remaining time). The full stack shows the average total time.

More **Queue** time means longer waits for capacity. More **Prefill** time means longer prompt processing. Longer **Decode** time can also mean longer answers, rather than slower generation.

## Requests

Check whether the server is keeping up and whether requests finish as expected. This row connects the amount of work being completed with queues, request sizes and problems.

- **Requests per Second** shows how many requests finish each second. **Running and Waiting** compares requests being processed with those queued for a slot.
- **Finish Reasons** shows why requests ended over the last 5 minutes. Investigate recurring `error` or `repetition` endings. `length` (token limit reached) and `abort` (client cancellation) can be expected, but sudden increases deserve attention.
- **Tokens per Request** estimates prompt and answer sizes. Longer prompts or answers can help explain slower responses.
- **Admission Rejections per Minute** counts requests refused because the server was full. **Corrupted Requests per Minute** flags requests that ended with corrupted output.

If **Waiting** keeps growing while completions level off, work is backing up. Check **Responsiveness** to see where the extra time is spent.

## Saturation

Spot pressure on the cache used by active requests. When space runs short, requests may wait or repeat work, delaying answers.

- **KV Cache Utilization** shows how full each engine's cache is. The **KV cache** stores results from processing the prompt and the answer so far, so the model can reuse them when generating the next token. Longer prompts, longer answers and more requests running at once use more space. The chart uses orange from 85% and red from 95% to highlight high usage.
- **Preemptions per Minute** shows how often requests are interrupted to free cache space for others. Repeating work can delay answers.

A nearly full cache matters most when **Waiting** grows or preemptions keep occurring. Check **Responsiveness** for the impact on answer times.

## Engines

Engines are the workers that handle requests inside the server. One engine can use several GPUs. Compare engines to spot uneven workloads or a worker falling behind.

- In the **table**, compare **Output Tokens per Second** and **Requests per Second** to see how much work each engine handles.
- **Waiting**, **Time to First Token** and **KV Cache** help spot queues, slow starts and cache pressure. **Preemptions** shows interruptions that cause repeated work.
- **Waiting Requests by Engine** tracks each queue over time. One queue growing while others stay empty can reveal uneven work distribution.
