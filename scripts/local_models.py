"""可选的本机推理服务。只读取本地 safetensors，默认仅监听回环地址。"""
import argparse
import threading
from typing import Literal

import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModel, AutoModelForCausalLM, AutoTokenizer

app = FastAPI()
lock = threading.Lock()
device = "cuda" if torch.cuda.is_available() else "cpu"
models = {}


def load(name, path, cls, *, dtype="auto"):
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = cls.from_pretrained(path, local_files_only=True, use_safetensors=True,
                                dtype=dtype).eval().to(device)
    models[name] = tokenizer, model


class Batch(BaseModel):
    model: Literal["BAAI/bge-small-zh-v1.5"]
    input: list[str] = Field(min_length=1, max_length=64)


@app.post("/v1/embeddings")
@torch.inference_mode()
def encode(batch: Batch):
    tokenizer, model = models[batch.model]
    with lock:
        inputs = tokenizer(batch.input, padding=True, truncation=True, max_length=512,
                           return_tensors="pt").to(device)
        output = model(**inputs).last_hidden_state[:, 0].float()
        values = torch.nn.functional.normalize(output, dim=1).tolist()
    return {"data": [{"index": i, "embedding": v} for i, v in enumerate(values)]}


class Prompt(BaseModel):
    model: Literal["Qwen/Qwen2.5-0.5B-Instruct"]
    messages: list[dict[str, str]]
    temperature: Literal[0] = 0


@app.post("/v1/chat/completions")
@torch.inference_mode()
def complete(prompt: Prompt):
    if prompt.model not in models:
        raise HTTPException(503, "未加载生成模型")
    tokenizer, model = models[prompt.model]
    with lock:
        text = tokenizer.apply_chat_template(prompt.messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(text, return_tensors="pt").to(device)
        result = model.generate(**inputs, max_new_tokens=192, do_sample=False)
        answer = tokenizer.decode(result[0, inputs.input_ids.shape[1]:], skip_special_tokens=True)
    return {"choices": [{"message": {"content": answer}}]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bge", required=True, help="BGE 中文模型目录")
    parser.add_argument("--qwen", help="可选的 Qwen2.5-0.5B-Instruct 目录")
    parser.add_argument("--qwen-cpu-fp32", action="store_true", help="CPU 缺少 BF16 加速时以 FP32 运行 Qwen")
    parser.add_argument("--port", type=int, default=18085)
    args = parser.parse_args()
    load("BAAI/bge-small-zh-v1.5", args.bge, AutoModel)
    if args.qwen:
        dtype = torch.float32 if device == "cpu" and args.qwen_cpu_fp32 else "auto"
        load("Qwen/Qwen2.5-0.5B-Instruct", args.qwen, AutoModelForCausalLM, dtype=dtype)
    uvicorn.run(app, host="127.0.0.1", port=args.port)
