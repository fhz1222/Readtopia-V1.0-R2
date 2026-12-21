"""Measure local Ollama chat on identical short inputs and two long inputs."""
import csv
import json
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx

from backend.app.config import ROOT, Settings

LINE = (
    "The shaded station used a calibrated thermometer. The dock station recorded the same depth. "
    "Observers logged water temperature at eight in the morning and four in the afternoon. "
    "These are synthetic observations for a reproducible context test.\n"
)
SHORT = (
    "Six rain-free days were observed. The shaded station averaged 23.4 degrees Celsius in the afternoon. "
    "The open station averaged 25.1 degrees Celsius in the afternoon."
)
HEADERS = [
    "运行ID", "题号", "模型及量化", "运行框架版本", "上下文", "输入tokens", "思考开关", "冷热启动",
    "CPU_GPU分配", "排队ms", "检索ms", "正文首字ms", "生成tokens每秒", "峰值显存MiB", "错误",
    "Ollama首字ms", "实际上下文", "总耗时ms", "输出tokens", "显存基线MiB", "结果",
]


class GpuSamples:
    def __enter__(self):
        self.process = None
        self.samples = []
        try:
            self.process = subprocess.Popen(
                ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-lms", "250"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            return self

        def read():
            for line in self.process.stdout:
                value = line.strip()
                if value.isdecimal():
                    self.samples.append(int(value))

        self.thread = threading.Thread(target=read, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        if self.process:
            self.process.terminate()
            self.process.wait(timeout=5)
            self.thread.join(timeout=2)
            self.process.stdout.close()


def measure(client, settings, version, case, context, temperature_state, material, run):
    row = dict(zip(HEADERS[:9], [
        run, case, settings.model, version, context, "", "关", temperature_state, "",
    ]))
    answer = []
    result = None
    with GpuSamples() as gpu:
        time.sleep(0.65)
        began = time.perf_counter()
        try:
            with client.stream("POST", "/api/chat", json={
                "model": settings.model, "stream": True, "think": False, "keep_alive": "10m",
                "options": {"num_ctx": context, "num_predict": 1024, "temperature": 0},
                "messages": [
                    {"role": "system", "content": "Use only the material. Answer with the two numbers and no more than two sentences."},
                    {"role": "user", "content": material + "\n\nWhat are the two afternoon averages in Celsius?"},
                ],
            }) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    item = json.loads(line)
                    if "error" in item:
                        raise ValueError(item["error"])
                    content = item.get("message", {}).get("content", "")
                    if content.strip() and "Ollama首字ms" not in row:
                        row["Ollama首字ms"] = round((time.perf_counter() - began) * 1000)
                    answer.append(content)
                    if item["done"]:
                        result = item
            if result is None:
                raise ValueError("stream ended before done=true")
            row["总耗时ms"] = round((time.perf_counter() - began) * 1000)
            row["输入tokens"] = result.get("prompt_eval_count", "")
            row["输出tokens"] = result.get("eval_count", "")
            if result.get("eval_duration"):
                row["生成tokens每秒"] = round(result["eval_count"] * 1e9 / result["eval_duration"], 2)
            ps = client.get("/api/ps")
            ps.raise_for_status()
            active = next((model for model in ps.json()["models"] if model["name"] == settings.model), None)
            if active:
                row["实际上下文"] = active.get("context_length", "")
                proportion = min(active["size_vram"] / active["size"], 1) if active["size"] else 0
                row["CPU_GPU分配"] = f"{1-proportion:.0%} CPU / {proportion:.0%} GPU"
            output = "".join(answer)
            row["结果"] = "两数正确" if "23.4" in output and "25.1" in output else "请检查输出"
        except (httpx.HTTPError, ValueError, KeyError) as error:
            row["错误"] = str(error)
    if gpu.samples:
        row["显存基线MiB"] = gpu.samples[0]
        row["峰值显存MiB"] = max(gpu.samples)
    return row


def main():
    settings = Settings()
    run = datetime.now().astimezone().strftime("CTX-%Y%m%d-%H%M%S")
    with httpx.Client(base_url=settings.ollama, trust_env=False, timeout=300) as client:
        version = client.get("/api/version").raise_for_status().json()["version"]
        models = client.get("/api/tags").raise_for_status().json()["models"]
        if not any(model["name"] == settings.model and model["size"] > 0 for model in models):
            raise SystemExit(f"Install the local model first: {settings.model}")
        target = ROOT / "evaluations/performance.csv"
        existing = list(csv.DictReader(target.open(encoding="utf-8", newline=""))) if target.exists() else []
        with target.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=HEADERS)
            writer.writeheader()
            writer.writerows(existing)
            file.flush()
            for context, repeats in ((8192, 131), (16384, 265)):
                client.post("/api/generate", json={"model": settings.model, "keep_alive": 0}).raise_for_status()
                for case, state, material in [
                    ("short", "冷", SHORT),
                    ("short", "热", SHORT),
                    ("long", "热", LINE * repeats + "\n" + SHORT),
                ]:
                    row = measure(client, settings, version, case, context, state, material, run)
                    writer.writerow(row)
                    file.flush()
                    print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
