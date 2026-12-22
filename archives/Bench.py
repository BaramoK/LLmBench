import time
from openai import OpenAI

client = OpenAI(base_url="http://192.168.10.100:10100/inference/v1", api_key="x")

start = time.perf_counter()
first = None
n_tokens = 0

stream = client.chat.completions.create(
    model="hf:mradermacher/DeepSeek-V4.1-Flash-1017-Distill-Qwen-9B-Abliterated-i1-GGUF/DeepSeek-V4.1-Flash-1017-Distill-Qwen-9B-Abliterated.i1-Q6_K.gguf",
    messages=[{"role": "user", "content": "Explique la relativité en 300 mots."}],
    stream=True,
    stream_options={"include_usage": True},
)

for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        if first is None:
            first = time.perf_counter()
        n_tokens += 1  # approximation : 1 chunk ≈ 1 token
    if chunk.usage:
        n_tokens = chunk.usage.completion_tokens  # valeur exacte si dispo

end = time.perf_counter()
print(f"TTFT : {first - start:.2f}s")
print(f"Débit : {n_tokens / (end - first):.1f} tok/s")