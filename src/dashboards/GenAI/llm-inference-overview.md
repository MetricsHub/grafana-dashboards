# LLM Inference Overview (MetricsHub)

A busy fleet can hide a struggling server. The **LLM Inference Overview** dashboard brings all monitored vLLM servers into one view, making it easier to spot growing queues, slow responses and servers that stop reporting.

Its purpose is to tell, at a glance, whether the fleet is healthy, how much work it does, how fast it answers, and what that work costs. It is built for the teams that run LLMs on their own GPUs and need to check that this hardware is used well.

The dashboard covers:

- **Health:** servers that stopped reporting and servers with warnings. The Current Issues row appears at the top only while there is something to show.
- **Activity:** requests, input and output tokens, by model and by server.
- **Responsiveness:** time to first token, time between engine outputs and request time, with the share of the queue, prefill and decode phases. One engine output can contain several tokens.
- **Saturation:** running and waiting requests, KV cache use, preemptions and admission rejections.
- **Efficiency:** GPU power, energy, electricity cost, tokens per kWh and cost per million tokens. Two optional price boxes compare that cost with the price of a commercial API.

The **Model** filter limits the page to one or more models. Links at the top open the **LLM Inference Server** and **NVIDIA GPUs Overview** dashboards, and the server tables link each server to its own page.

## Current Issues

This row appears at the top only when something is wrong. When everything is fine, it is hidden and the **Current Issues** tile of **Fleet** reads 0.

- **Critical:** servers with at least one critical problem.
- **Warning:** servers with at least one warning.
- **Requests Refused:** requests the servers turned away because they were full, over the selected period.
- **Problems:** one line per problem, worst first, with its server, model and **Since** indication. Click a line to open that server. **Since** reflects observed telemetry, not necessarily the exact time the problem began.

A server is critical when it has stopped reporting for 5 minutes.

## Fleet

Fleet brings the main numbers together: reporting servers and models, configured GPUs, request and token activity, response times, and GPU power, energy and electricity costs. The per-model throughput charts show which workloads account for the traffic and how activity changes over time.

A few panels are especially useful:

- **Output Tokens per Second** shows how much text the fleet is generating. Read it alongside **Time to First Token**, the average wait before a request receives its first output, to follow both throughput and responsiveness.
- **Cost per Million Output Tokens** and **Output Tokens per kWh** put electricity use in relation to the work produced. They help compare efficiency across model selections or periods with similar workloads.
- **Output Covered by Power Data** shows the share of estimated output included in those efficiency figures. A low percentage means they describe only part of the selected workload.

The throughput and response-time tiles use the last 5 minutes. Token totals, energy and electricity costs cover the selected time range; **Total Power** shows the current draw of the listed GPUs.

## Efficiency

See how much output the GPUs deliver for the electricity they use. Spot idle capacity and compare efficiency across similar workloads.

- **Output Tokens per kWh by Model** and **Cost per Million Output Tokens by Model** track efficiency over time. Higher tokens per kWh means more output for the same energy; lower cost means cheaper electricity per output.
- **Idle GPU Hours** adds up time spent at 5% utilization or less over the selected period, helping spot unused capacity.
- **Efficiency by Server** compares GPU use, power, energy and cost. Start with **Output Tokens per kWh**; compare **GPUs Measured** with **GPUs** to spot missing power readings. Click a server to investigate.
- **Equivalent API Cost** estimates the bill for sending the same workload to a paid AI service instead of running it on local GPUs. The prices at the top default to **$0.60 per million input tokens** and **$0.80 per million output tokens**, and can be changed. These prices apply to all included models over the selected period. Compare it with Fleet's **Energy Cost**, which covers electricity only; local hardware and hosting also cost money.

## Models

Compare AI models to see which handle the most traffic, respond fastest, and use electricity most efficiently. Each row combines all servers running the same model. Click a model to focus on it.

- **Servers** and **GPUs** show the resources behind each model. Higher throughput may simply come from more hardware.
- **Output Tokens per Second** and **Output Trend** show the generation rate and how it changes over the selected period.
- **Input Tokens per Request** and **Output Tokens per Request** give a rough guide to prompt and answer size. Longer requests mean more work; requests still running can affect these estimates.
- **Cache Hit** shows the share of input tokens reused from cache, avoiding repeated work.
- **Time to First Token** and **Request Time** show the average wait for the first output and the average duration of a completed request.
- **Output Tokens per kWh** measures energy efficiency: higher means more generated tokens for the same GPU energy.
- **Cost per Million Output Tokens** measures electricity expense and also depends on the site's tariff and PUE.
- **Cost per 1,000 Requests** is useful for embedding models running on GPUs.
- **Equivalent API Cost** estimates the bill for the selected period at the entered API prices. The same input and output prices apply to every included model.

For example, a model producing **150,000 tokens per kWh** generates 50% more tokens for the same GPU energy than one producing **100,000**. This compares deployed setups: use similar tasks, request sizes and hardware, since traffic, caching and idle time affect the results. Tokenization and response quality also matter when choosing between models.

Rates and response times cover the last 5 minutes; token totals, energy and cost figures cover the selected period. Models no longer being served retain their historical totals, with **0** servers and dashes for recent readings.

## Servers

Use this table to find the servers that need attention. Spot slow responses, requests waiting in a queue, or a server that has stopped reporting. Click a server to investigate.

Each row shows a server and its model. **Host** and **Port** identify the server.

- **Status** shows **OK**, **Warning** or **Not reporting**. Start here to find servers needing attention.
- **Output Tokens per Second** shows how much output each server generates.
- **Time to First Token** shows the average wait before the first output arrives.
- **Running** and **Waiting** show requests being processed and those still in the queue.
- **KV Cache** shows how full the request cache is. Near 100%, new requests may have to wait.

Rates, **Time to First Token** and **Time Between Outputs** use the last 5 minutes. **Running**, **Waiting** and **KV Cache** show current readings. **Output Trend** and **Request Time** span the selected period; Request Time displays the average of its plotted values.

## Tokens

Track busy periods and see which servers handle most of the work. Input tokens are the text models read; output tokens are the text they generate.

- **Output Tokens per Second** shows how the fleet's generation rate changes over time.
- **Input Tokens per Second by Cache State** splits input into newly computed tokens and tokens reused from cache. Reuse avoids repeated work.
- **Cache Hit Ratio by Model** shows the share of input tokens reused by each model.
- **Top Servers by Output Tokens per Second** lists the ten servers generating the most output over the last 5 minutes.
- **Output Tokens by Server** shows each server's total output over the selected period. Click a tile to investigate that server.

Some models process input without generating output tokens, so check both input and output activity.

## Responsiveness

See how long models take to answer and where requests spend their time. Use this row to investigate slow starts, slow generation and long queues.

- **Time to First Token by Model** shows the average wait before the first output.
- **Time Between Outputs by Model** shows the average gap between engine outputs. One output can contain several tokens.
- **Request Time by Model** shows how long completed requests took, from arrival at the server to completion.
- **Where Request Time Goes** splits that time into waiting for a slot (**Queue**), processing the prompt (**Prefill**) and generating the answer (**Decode**). **Other** covers the remaining time.
- **Slowest Servers to First Token** lists the ten servers with the longest average wait for the first output over the last 5 minutes. Click a server to investigate.

The charts follow the selected time range. Timings are measured at the server and shown as averages; individual requests can take longer.

To investigate a slowdown, select one model and look for changes from its usual response times:

- **Slow to start:** check **Where Request Time Goes**. More **Queue** time means more waiting for a slot; more **Prefill** time means more time processing prompts. **Slowest Servers to First Token** helps locate the affected servers.
- **Longer gaps between outputs:** compare **Time Between Outputs** across the **Servers** table. Open a slow server to check its output rate, queues and GPU readings.
- **Slow to finish:** check **Decode** time and **Output Tokens per Request**. Longer answers may explain higher request times even when generation speed has not changed.

## Requests

See whether requests move through the fleet smoothly. Read the completion rate alongside queues and finish reasons to spot where work is backing up.

If queues keep growing while completions level off, investigate capacity or slow processing. Rejections show requests being turned away; errors show requests failing during processing. The queue-wait ranking helps locate the servers with the longest waits.

- **Requests per Second by Model** shows how many requests finish each second for each model.
- **Finish Reasons** shows why requests ended over the last 5 minutes, including normal completion, token limits, client cancellations and server errors.
- **Running and Waiting** compares requests being processed with those queued for a slot. A growing queue means work is backing up.
- **Admission Rejections per Minute** shows requests turned away before processing because servers could not accept more work.
- **Top Servers by Mean Queue Wait** lists the ten servers with the longest average queue wait among requests finished in the last 5 minutes. Click a row to investigate.

Check **Waiting** alongside the queue-wait ranking: a server with no completed requests will not appear in that ranking, even if its queue is full.

Investigate recurring `error` or `repetition` endings. `length` and `abort` can be expected, but deserve attention when answers are cut short or cancellations increase unexpectedly.

## Saturation

Spot servers struggling to keep up. This row shows where queues build up and pressure on the request cache can slow answers.

- **KV Cache by Server** shows how full the cache for active requests is over time, from blue for empty to red for full. Gray means missing readings.
- **Waiting Requests by Server** shows how many requests are queued on each server.
- **Preemptions per Minute** shows how often requests are interrupted to free cache space. Repeating work can delay answers.

A nearly full cache matters most when queues also grow or preemptions keep occurring. Open the affected server from the **Servers** table to investigate.
