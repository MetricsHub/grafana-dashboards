#!/usr/bin/env python3
"""Fake vLLM servers for the simulated GPU fleet. Standard library only.

Each server answers /metrics like the OpenAI-compatible server of vLLM 0.34.0, with the series the MetricsHub vLLM connector reads: tokens, finished requests, time per phase, time to first token, running and waiting requests, KV cache and admission rejections. It answers /health too, which the connector checks at each collection. A server that is stopped or that fails a read answers /health as it answers /metrics.

A server runs on some cards of one simulated host. Its load is the load of those cards, taken from fake-dcgm-exporter.py at the same clock time, so its tokens rise and fall with the power the fake dcgm-exporter reports for the same cards. A server whose card has a thermal fault in the fake dcgm-exporter runs at the clock of that card, so it queues more and answers later.

  python fake-vllm.py --fleet --port 8001              serve every server of the fleet, on consecutive ports
  python fake-vllm.py --fleet --cases --port 8001      the same, plus the replay cases of the LLM Inference dashboards, 20 ports higher
  python fake-vllm.py --resources --port 8001          print the MetricsHub resources for them, and exit. Add --cases for the cases
"""

import argparse
import hashlib
import http.server
import importlib.util
import os
import random
import socketserver
import sys
import threading
import time


def load_simulator():
    """The fake dcgm-exporter, loaded as a module. Its file name has a hyphen, so a plain import cannot name it."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake-dcgm-exporter.py")
    spec = importlib.util.spec_from_file_location("fake_dcgm_exporter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SIM = load_simulator()

# What one card gives at full load, by generation. Plausible figures, not measured ones.
#   out: output tokens per second
#   kv:  KV cache capacity in tokens
CARD = {
    "v100": dict(out=350, kv=90_000),
    "a100": dict(out=1100, kv=260_000),
    "h100": dict(out=2400, kv=280_000),
    "h200": dict(out=2800, kv=520_000),
    "b200": dict(out=5200, kv=680_000),
    "l40s": dict(out=700, kv=150_000),
}

# The servers: host, served model name, first card, number of cards. The hosts are the ones of the fake dcgm-exporter fleet.
#
# Every host runs one server on its eight cards, except dev-nvidia-03, which runs two servers on four cards each. On that host the tokens of a server cannot be set against the power of the whole host, only against the power of its own cards, which is what the gpuUuids list of a resource is for.
SERVERS = [
    ("dev-nvidia-02", "llama-3.3-70b", 0, 8),
    ("dev-nvidia-03", "llama-3.3-70b", 0, 4),
    ("dev-nvidia-03", "qwen3-32b", 4, 4),
    ("dev-nvidia-04", "llama-3.3-70b", 0, 8),
    ("dev-nvidia-05", "qwen3-32b", 0, 8),
    ("dev-nvidia-06", "llama-3.3-70b", 0, 8),
    ("dev-nvidia-07", "llama-3.3-70b", 0, 8),
    ("dev-nvidia-08", "llama-3.3-70b", 0, 8),
    ("dev-nvidia-09", "mistral-small-24b", 0, 8),
    ("dev-nvidia-10", "mistral-small-24b", 0, 8),
    ("dev-nvidia-11", "qwen3-32b", 0, 8),
    ("dev-nvidia-12", "mistral-small-24b", 0, 8),
    ("dev-nvidia-13", "mistral-small-24b", 0, 8),
]

# The replay cases take the first six cards of this host. With --cases its server of the fleet keeps the last two.
CASE_HOST = "dev-nvidia-13"
CASE_HOST_CARDS = (6, 2)
# A UUID no card has, for a server whose list is wrong.
UNKNOWN_UUID = "GPU-00000000-0000-0000-0000-000000000000"

# How the finished requests split by the reason they finished.
FINISHED = (("stop", 0.905), ("length", 0.08), ("abort", 0.012), ("error", 0.002), ("repetition", 0.001))

# The two reasons vLLM gives for refusing a request at admission, and their share.
REJECTED = (("max_num_queued_reqs", 0.7), ("max_num_queued_tokens", 0.3))


def fleet_host(name):
    """Generation, load profile and seed of a host of the fake dcgm-exporter fleet. The seed is the one --fleet gives it there."""
    for index, (host, gen, profile, _gpus, _mig, _faults, _down) in enumerate(SIM.FLEET):
        if host == name:
            return gen, profile, index + 1
    raise SystemExit(f"{name} is not a host of the fake dcgm-exporter fleet")


class FakeServer:
    """One vLLM server on some cards of one simulated host."""

    # What a replay case changes: the engines of the server, how its finished requests split, whether its page has the rejection counter, and the corrupted requests it has counted, if it counts them.
    case = None
    engines = ("0",)
    finished = FINISHED
    has_rejections = True
    corrupted = None

    def __init__(self, host, gen, profile, seed, model, first_card, cards):
        self.host, self.gen, self.profile, self.seed, self.model = host, gen, profile, seed, model
        self.cards = list(range(first_card, first_card + cards))
        # The character of the server, fixed for its lifetime: how much of its input comes from a cache, how long its prompts are for the text it writes, and how long its answers are.
        fixed = random.Random(int(hashlib.sha256(f"{host}/{model}/{first_card}".encode()).hexdigest()[:8], 16))
        self.cache_share = 0.55 + 0.35 * fixed.random()
        self.input_per_output = 4.0 + 8.0 * fixed.random()
        self.output_per_request = 180.0 + 340.0 * fixed.random()
        # Every counter starts at zero when the simulator starts, as in the fake dcgm-exporter and for the same reason: a restart must not read as a lifetime arriving at once.
        self.acc = {}
        self.lock = threading.Lock()

    def uuids(self):
        """The UUIDs the fake dcgm-exporter reports for the cards of this server."""
        return [f"GPU-{SIM.gpu_uuid(self.host, f'gpu{card}')}" for card in self.cards]

    def size(self):
        """How many cards of work the server does."""
        return len(self.cards)

    def load(self, t):
        """0 to 1, the mean load of the cards of this server at this moment."""
        loads = [SIM.load_at(self.profile, t, SIM.card_seed(self.host, str(card), self.seed)) for card in self.cards]
        return sum(loads) / len(loads)

    def speed(self):
        """1, or the clock share of a card of this server that has a thermal fault. A model split over several cards waits for the slowest one at every layer, so that card sets the pace of the whole server."""
        faults = next((entry[5] for entry in SIM.FLEET if entry[0] == self.host), {})
        return SIM.THERMAL_CLOCK if any(faults.get(str(card)) == "thermal" for card in self.cards) else 1.0

    def busy(self, t):
        """The load of the cards as a share of what the server can do at its pace. Above 1 when it is too slow for the requests it gets."""
        return self.load(t) / self.speed()

    def model_now(self, t):
        """The model the server serves at this moment."""
        return self.model

    def status(self, t):
        """ok, error when the page answers 503, or down when the server does not answer at all."""
        return "ok"

    def running(self, engine, t, load):
        return round(load * self.size() * 6 / len(self.engines))

    def requests_per_second(self, load):
        """The requests the server finishes in a second. A slow server writes what it is asked for until it is full, and no more."""
        return CARD[self.gen]["out"] * self.size() * min(load, 1.0) * self.speed() / self.output_per_request

    def queue_time(self, load):
        """The seconds a request waits before the server takes it. The queue is short until the server is nearly full."""
        return 0.004 + 6.0 * max(0.0, load - 0.8) ** 2

    def waiting(self, engine, t, load):
        """The requests that arrive while one of them waits, so the gauge agrees with the queue time the counters carry."""
        return round(self.requests_per_second(load) * self.queue_time(load) / len(self.engines))

    def add(self, key, amount):
        self.acc[key] = self.acc.get(key, 0.0) + amount

    def tick(self, dt, t):
        """Advance the counters by dt seconds of work at the load of this moment."""
        speed = self.speed()
        load = self.busy(t)
        requests = self.requests_per_second(load) * dt
        output = requests * self.output_per_request
        prompt = output * self.input_per_output
        cached = prompt * self.cache_share
        # Time per request. Prefill follows the prompt tokens that were not cached, and decoding slows down as the batch grows. Both also follow the pace of the server.
        queue_s = self.queue_time(load)
        prefill_s = (0.08 + (prompt - cached) / max(requests, 1e-9) / 6000.0) / speed
        decode_s = self.output_per_request / (62.0 * (1.15 - 0.4 * min(load, 1.0)) * speed)
        # The wait for the first token, as vLLM measures it from the arrival of a request: the time its front end takes before the queue, then the queue, then prefill.
        first_token_s = 0.05 + 0.1 * min(load, 1.0) + queue_s + prefill_s
        # A full server refuses some requests and preempts some others.
        refused = requests * 0.015 if load > 0.93 else 0.0
        preempted = requests * 0.003 if load > 0.9 else 0.0
        with self.lock:
            self.add("output", output)
            self.add("prompt", prompt)
            self.add("cached", cached)
            self.add("requests", requests)
            self.add("queue_s", requests * queue_s)
            self.add("prefill_s", requests * prefill_s)
            self.add("decode_s", requests * decode_s)
            self.add("first_token_s", requests * first_token_s)
            self.add("preempted", preempted)
            self.add("refused", refused)

    def render(self):
        t = time.time()
        load = self.busy(t)
        model = self.model_now(t)
        with self.lock:
            acc = dict(self.acc)
        # The engines of a server share its work equally.
        part = 1.0 / len(self.engines)

        def whole(key, share=1.0):
            """A counter of whole things, written as vLLM writes it."""
            return f"{float(int(acc.get(key, 0.0) * share))}"

        out = []

        def family(name, kind, text, samples):
            out.append(f"# HELP {name} {text}")
            out.append(f"# TYPE {name} {kind}")
            out.extend(samples)

        def per_engine(name, value):
            """One sample per engine, with the labels vLLM gives its engine series."""
            return [f'{name}{{engine="{engine}",model_name="{model}"}} {value(engine)}' for engine in self.engines]

        family("vllm:num_requests_running", "gauge", "Number of requests in model execution batches.",
               per_engine("vllm:num_requests_running", lambda e: float(self.running(e, t, load))))
        family("vllm:num_requests_waiting", "gauge", "Number of requests waiting to be processed.",
               per_engine("vllm:num_requests_waiting", lambda e: float(self.waiting(e, t, load))))
        family("vllm:kv_cache_usage_perc", "gauge", "KV-cache usage. 1 means 100 percent usage.",
               per_engine("vllm:kv_cache_usage_perc", lambda e: f"{min(0.98, 0.08 + 0.85 * load):.6f}"))
        family("vllm:prefix_cache_queries", "counter", "Prefix cache queries, in terms of number of queried tokens.",
               per_engine("vllm:prefix_cache_queries_total", lambda e: whole("prompt", part)))
        family("vllm:prefix_cache_hits", "counter", "Prefix cache hits, in terms of number of cached tokens.",
               per_engine("vllm:prefix_cache_hits_total", lambda e: whole("cached", part)))
        family("vllm:num_preemptions", "counter", "Cumulative number of preemption from the engine.",
               per_engine("vllm:num_preemptions_total", lambda e: whole("preempted", part)))
        family("vllm:prompt_tokens", "counter", "Number of prefill tokens processed.",
               per_engine("vllm:prompt_tokens_total", lambda e: whole("prompt", part)))
        family("vllm:prompt_tokens_cached", "counter", "Number of cached prompt tokens.",
               per_engine("vllm:prompt_tokens_cached_total", lambda e: whole("cached", part)))
        family("vllm:generation_tokens", "counter", "Number of generation tokens processed.",
               per_engine("vllm:generation_tokens_total", lambda e: whole("output", part)))
        family("vllm:request_success", "counter", "Count of successfully processed requests.",
               [f'vllm:request_success_total{{engine="{engine}",finished_reason="{reason}",model_name="{model}"}} {whole("requests", share * part)}'
                for engine in self.engines for reason, share in self.finished])
        for phase, key, text in (("queue", "queue_s", "Histogram of time spent in WAITING phase for request."),
                                 ("prefill", "prefill_s", "Histogram of time spent in PREFILL phase for request."),
                                 ("decode", "decode_s", "Histogram of time spent in DECODE phase for request.")):
            name = f"vllm:request_{phase}_time_seconds"
            family(name, "histogram", text,
                   per_engine(f"{name}_count", lambda e: whole("requests", part))
                   + per_engine(f"{name}_sum", lambda e, key=key: acc.get(key, 0.0) * part))
        # A real server counts a request here when its first token comes back, a little before it finishes. This one counts the finished requests, so the two counts are the same.
        family("vllm:time_to_first_token_seconds", "histogram", "Histogram of time to first token in seconds.",
               per_engine("vllm:time_to_first_token_seconds_count", lambda e: whole("requests", part))
               + per_engine("vllm:time_to_first_token_seconds_sum", lambda e: acc.get("first_token_s", 0.0) * part))
        # The whole time of a request: its wait for the first token, then its decode time.
        family("vllm:e2e_request_latency_seconds", "histogram", "Histogram of e2e request latency in seconds.",
               per_engine("vllm:e2e_request_latency_seconds_count", lambda e: whole("requests", part))
               + per_engine("vllm:e2e_request_latency_seconds_sum", lambda e: (acc.get("first_token_s", 0.0) + acc.get("decode_s", 0.0)) * part))
        # One interval for every output token after the first one of a request. The time of the intervals is the decode time.
        intervals = max(0, int(acc.get("output", 0.0)) - int(acc.get("requests", 0.0)))
        family("vllm:inter_token_latency_seconds", "histogram", "Histogram of inter-token latency in seconds.",
               per_engine("vllm:inter_token_latency_seconds_count", lambda e: float(int(intervals * part)))
               + per_engine("vllm:inter_token_latency_seconds_sum", lambda e: acc.get("decode_s", 0.0) * part))
        capacity = int(CARD[self.gen]["kv"] * self.size() * part)
        family("vllm:cache_config_info", "gauge", "Information of the LLMEngine CacheConfig",
               [f'vllm:cache_config_info{{block_size="16",engine="{engine}",kv_cache_size_tokens="{capacity}",num_gpu_blocks="{capacity // 16}"}} 1.0'
                for engine in self.engines])
        if self.corrupted is not None:
            family("vllm:corrupted_requests", "counter", "Corrupted requests, in terms of total number of requests with NaNs in logits.",
                   per_engine("vllm:corrupted_requests_total", lambda e: float(self.corrupted)))
        if self.has_rejections:
            # Counted by the front end for the whole server, so it has no engine label.
            family("vllm:admission_rejections", "counter", "Number of admission attempts rejected by a queue limit, by reason.",
                   [f'vllm:admission_rejections_total{{model_name="{model}",reason="{reason}"}} {whole("refused", share)}'
                    for reason, share in REJECTED])
        return "\n".join(out) + "\n"


# ---------------------------------------------------------------- Replay cases
class CaseServer(FakeServer):
    """A server of the replay cases of the LLM Inference dashboards.

    It lists some cards of CASE_HOST, or none, and works at a low load of its own, so that what it shows does not depend on what those cards do and stays small beside the fleet.
    """

    def __init__(self, case, model, cards=(), extra_uuids=()):
        gen, profile, seed = fleet_host(CASE_HOST)
        super().__init__(CASE_HOST, gen, profile, seed, model, 0, 0)
        self.case, self.cards, self.extra_uuids = case, list(cards), list(extra_uuids)

    def uuids(self):
        return super().uuids() + self.extra_uuids

    def size(self):
        return max(1, len(self.cards))

    def load(self, t):
        return 0.1

    def restart(self):
        """Counters at zero, as after a restart of the server."""
        with self.lock:
            self.acc = {}


class TwoEngines(CaseServer):
    """Two engines that are equally busy, to check that picking one of them changes the workload panels and not the Efficiency row.

    For 20 minutes of every half hour one request waits, and the two engines take turns holding it every 3 minutes. Each engine sees its queue at 0 within any 5 minutes while the server never empties. The last 10 minutes have no queue.
    """
    engines = ("0", "1")

    def waiting(self, engine, t, load):
        moment = t % 1800
        if moment >= 1200:
            return 0
        return 1 if str(int(moment // 180) % 2) == engine else 0


class ModelChange(CaseServer):
    """Serves one model on the hour and another on the half hour, on the same port, as a server restarted with another model does."""
    MODELS = ("case-model-a", "case-model-b")
    served = None

    def model_now(self, t):
        return self.MODELS[int(t // 1800) % 2]

    def tick(self, dt, t):
        model = self.model_now(t)
        if model != self.served:
            self.restart()
            self.served = model
        super().tick(dt, t)


class Embedding(CaseServer):
    """An embedding server: it finishes two requests a second and never writes a token, so it has first outputs and no output interval."""
    finished = (("stop", 1.0),)

    def tick(self, dt, t):
        requests = 20.0 * self.load(t) * dt
        with self.lock:
            self.add("prompt", requests * 300.0)
            self.add("requests", requests)
            self.add("queue_s", requests * 0.002)
            self.add("prefill_s", requests * 0.015)
            self.add("first_token_s", requests * 0.02)


class LongPrefill(CaseServer):
    """One request at a time, every 20 minutes: 15 minutes reading a long prompt, with nothing finished and no token written, then its answer."""
    PERIOD, BUSY = 1200, 900
    finished = (("stop", 1.0),)

    def running(self, engine, t, load):
        return 1 if t % self.PERIOD < self.BUSY else 0

    def waiting(self, engine, t, load):
        return 0

    def tick(self, dt, t):
        before, now = (t - dt) % self.PERIOD, t % self.PERIOD
        if before < self.BUSY <= now:
            with self.lock:
                self.add("prompt", 60000.0)
                self.add("output", 400.0)
                self.add("requests", 1.0)
                self.add("queue_s", 0.01)
                self.add("prefill_s", 880.0)
                self.add("decode_s", 19.0)
                self.add("first_token_s", 881.0)


class NoGpuList(CaseServer):
    """A server whose resource has no gpuUuids, and whose page has no rejection counter, as a release of vLLM without admission control."""
    has_rejections = False


class UnknownUuid(CaseServer):
    """A server whose gpuUuids names a card that does not exist, and that counted 7 corrupted requests once and none since."""
    corrupted = 7


class QueueThenStop(CaseServer):
    """An hour by the clock: the server starts with 3 requests waiting and keeps them 10 minutes, with one failed read after 2 minutes. It then runs 20 minutes with no queue, and is down for the last 30 minutes."""

    def phase(self, t):
        moment = t % 3600
        if moment >= 1800:
            return "down"
        if 120 <= moment < 190:
            return "hole"
        return "queue" if moment < 600 else "quiet"

    def status(self, t):
        return {"down": "down", "hole": "error"}.get(self.phase(t), "ok")

    def waiting(self, engine, t, load):
        return 3 if self.phase(t) in ("queue", "hole") else 0

    def tick(self, dt, t):
        if self.phase(t) == "down":
            self.restart()
            return
        super().tick(dt, t)


def case_servers():
    """The replay cases. Two of them list the same card, which is the case of a shared card."""
    return [
        TwoEngines("two-engines", "case-two-engines", cards=(0, 1)),
        CaseServer("shared-card-a", "case-shared-a", cards=(2,)),
        CaseServer("shared-card-b", "case-shared-b", cards=(2,)),
        ModelChange("model-change", ModelChange.MODELS[0], cards=(3,)),
        Embedding("embedding", "case-embedding", cards=(4,)),
        LongPrefill("long-prefill", "case-long-prefill", cards=(5,)),
        NoGpuList("no-gpu-list", "case-no-gpu-list"),
        UnknownUuid("unknown-uuid", "case-unknown-uuid", extra_uuids=(UNKNOWN_UUID,)),
        QueueThenStop("queue-then-stop", "case-queue-then-stop"),
    ]


def make_handler(server):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            # A vLLM server answers 404 on /, and so does this one.
            path = self.path.split("?")[0]
            if path not in ("/metrics", "/health"):
                self.send_error(404)
                return
            status = server.status(time.time())
            if status == "down":
                # No answer at all, as from a server that is gone: the connection closes with nothing sent.
                self.close_connection = True
                return
            if status == "error":
                self.send_error(503)
                return
            if path == "/health":
                # 200 with an empty body, as vLLM answers. The MetricsHub vLLM connector checks it at each collection.
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            time.sleep(random.uniform(0.004, 0.02))
            body = server.render().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return Handler


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def resources(servers, ports):
    """The MetricsHub resources for these servers, as text to paste after the ones of the fake dcgm-exporter."""
    blocks = []
    seen = {}
    for server, port in zip(servers, ports):
        if server.case:
            name = f"{server.host}-vllm-{server.case}"
        else:
            seen[server.host] = seen.get(server.host, 0) + 1
            name = f"{server.host}-vllm" + ("" if seen[server.host] == 1 else f"-{seen[server.host]}")
        lines = [
            f"      {name}:",
            "        attributes:",
            f"          host.name: {server.host}",
            "          host.type: linux",
            "        protocols:",
            "          http:",
            "            hostname: localhost",
            "            https: false",
            f"            port: {port}",
            "            timeout: 30",
            # An additionalConnectors entry forces its connector by itself, so the resource needs no connectors line.
            "        additionalConnectors:",
            "          vLLM:",
            "            uses: vLLM",
        ]
        if server.uuids():
            lines += ["            variables:", f"              gpuUuids: {','.join(server.uuids())}"]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000, help="port of the server, or of the first one with --fleet")
    ap.add_argument("--host-name", default="dev-nvidia-02", help="a host of the fake dcgm-exporter fleet")
    ap.add_argument("--model", default="llama-3.3-70b", help="served model name")
    ap.add_argument("--first-card", type=int, default=0, help="index of the first card the server runs on")
    ap.add_argument("--cards", type=int, default=8, help="number of cards the server runs on")
    ap.add_argument("--fleet", action="store_true", help="serve every server of the fleet on consecutive ports")
    ap.add_argument("--cases", action="store_true", help="also serve the replay cases of the LLM Inference dashboards, from 20 ports above --port")
    ap.add_argument("--resources", action="store_true", help="print the MetricsHub resources for the servers, and exit")
    a = ap.parse_args()

    chosen = SERVERS if a.fleet or a.resources or a.cases else [(a.host_name, a.model, a.first_card, a.cards)]
    if a.cases:
        # The cases take the first cards of their host, so its server of the fleet keeps the others.
        chosen = [(host, model, *CASE_HOST_CARDS) if host == CASE_HOST else (host, model, first, cards) for host, model, first, cards in chosen]
    servers = [FakeServer(host, *fleet_host(host), model, first, cards) for host, model, first, cards in chosen]
    ports = [a.port + index for index in range(len(servers))]
    if a.cases:
        cases = case_servers()
        ports += [a.port + 20 + index for index in range(len(cases))]
        servers += cases

    if a.resources:
        sys.stdout.write(resources(servers, ports))
        return 0

    def ticker():
        last = time.time()
        while True:
            time.sleep(1.0)
            now = time.time()
            dt, last = now - last, now
            for server in servers:
                server.tick(dt, now)

    threading.Thread(target=ticker, daemon=True).start()

    for server, port in zip(servers, ports):
        listener = Server((a.bind, port), make_handler(server))
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        if server.case:
            listed = ",".join(str(card) for card in server.cards) or "-"
            print(f"{server.host:14s} case {server.case:16s} cards={listed:4s} http://{a.bind}:{port}/metrics", flush=True)
            continue
        cards = f"{server.cards[0]}-{server.cards[-1]}"
        print(f"{server.host:14s} {server.model:18s} cards={cards:4s} {server.gen.upper():5s} "
              f"profile={server.profile:9s} http://{a.bind}:{port}/metrics", flush=True)

    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
