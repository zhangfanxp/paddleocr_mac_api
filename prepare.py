"""Fetch official weights, verify, then test before selecting the local model."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from settings import ACTIVE, DIRS, MODELS, ROOT, init_config, addresses

MS_REPO = "PaddlePaddle/PaddleOCR-VL-1.8"
HF_REPO = "mlx-community/PaddleOCR-VL-1.8-bf16"
HF_REV = "219fa00947a7e8b1af42acf87fe7ad0ab0c29198"
MS_SHA = "f81de9c1db9fa5efcc0e7b330ae139303293706c071bbaeea2b0e8cd21c66b61"
HF_SHA = "9757e8f01b4aeb375512025b1c180514df7a27837f58a30fce02179a01cc9d2c"
ALLOW = ["*.json", "*.jinja", "*.txt", "model.safetensors", "*.model", "LICENSE*"]
OFFLINE = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")

def verify(folder, expected=None):
    for name in ("config.json", "tokenizer_config.json", "tokenizer.json", "model.safetensors"):
        f = folder / name
        if not f.is_file() or f.stat().st_size < 10:
            raise ValueError(f"缺少完整文件 {f}")
    conf = json.loads((folder / "config.json").read_text())
    if conf.get("model_type") != "paddleocr_vl" or conf.get("quantization") or conf.get("model_file"):
        raise ValueError("配置与未量化的 PaddleOCR-VL 模型不符")
    with (folder / "model.safetensors").open("rb") as fd:
        sha = hashlib.file_digest(fd, "sha256").hexdigest()
    if expected and sha != expected:
        raise ValueError(f"权重 SHA-256 与固定版本不符：{sha}。请检查下载文件或使用其他来源。")
    print(f"权重 SHA-256  {sha}", flush=True)
    return sha

def probe(folder):
    subprocess.run([sys.executable, "-u", str(ROOT / "engine.py"), str(folder)],
                   check=True, env=OFFLINE, cwd=ROOT)

def from_ms(dest):
    from modelscope.hub.snapshot_download import snapshot_download
    raw = MODELS / "PaddleOCR-VL-1.8-original"
    print("从魔搭下载官方原始权重", MS_REPO, flush=True)
    snapshot_download(model_id=MS_REPO, local_dir=str(raw),
                      allow_patterns=ALLOW, max_workers=3)
    verify(raw, MS_SHA)
    with tempfile.TemporaryDirectory(dir=MODELS, prefix=".convert-") as tmp:
        converted = Path(tmp) / "mlx"
        print("使用 mlx-vlm 本地转换为 BF16，不做低比特量化。", flush=True)
        subprocess.run([str(ROOT / ".venv/bin/mlx_vlm.convert"), "--hf-path", str(raw),
                        "--mlx-path", str(converted), "--dtype", "bfloat16"],
                       check=True, env=OFFLINE, cwd=ROOT)
        # Keep the source processor, tokenizer and chat template as in the MLX card.
        for name in ("preprocessor_config.json", "processor_config.json", "tokenizer.json",
                     "tokenizer_config.json", "special_tokens_map.json", "added_tokens.json",
                     "chat_template.jinja", "generation_config.json", "LICENSE", "tokenizer.model"):
            f = raw / name
            if f.is_file():
                shutil.copyfile(f, converted / name)
        sha = verify(converted)
        probe(converted)
        if dest.exists():
            raise RuntimeError(f"{dest} 已经存在，请将它移到备份目录后重试。")
        converted.rename(dest)
    return sha

def from_hf(dest):
    from huggingface_hub import snapshot_download
    print("从 Hugging Face 直接下载 MLX BF16 成品", HF_REPO, HF_REV, flush=True)
    snapshot_download(repo_id=HF_REPO, revision=HF_REV, local_dir=str(dest),
                      allow_patterns=ALLOW, max_workers=3)
    sha = verify(dest, HF_SHA)
    probe(dest)
    return sha

def prepare(source):
    dest = DIRS[source]
    marker = dest / ".verified.sha256"
    if marker.exists():
        expected = HF_SHA if source == "hf" else marker.read_text().strip()
        print("复用已校验的本地模型", dest)
        sha = verify(dest, expected)
        probe(dest)
    else:
        sha = from_hf(dest) if source == "hf" else from_ms(dest)
        marker.write_text(sha + "\n")
    data = {"source": source, "repo": MS_REPO if source == "ms" else HF_REPO,
            "weights_sha256": sha, "upstream_sha256": MS_SHA if source == "ms" else HF_SHA}
    tmp = ACTIVE.with_suffix(".new")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, ACTIVE)
    print("当前权重目录", dest)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=("auto", "ms", "hf"), nargs="?", default="auto")
    source = parser.parse_args().source
    MODELS.mkdir(exist_ok=True)
    init_config()
    sources = [source]
    if source == "auto":
        sources = ["ms", "hf"]
        if ACTIVE.exists():
            current = json.loads(ACTIVE.read_text())["source"]
            if current in sources:
                sources = [current] + [s for s in sources if s != current]
    for index, item in enumerate(sources):
        try:
            prepare(item)
            break
        except Exception as err:
            print(f"来源 {item} 未成功：{type(err).__name__}: {err}", file=sys.stderr)
            if index == len(sources) - 1:
                raise
            print(f"将尝试备用来源 {sources[index + 1]}。先前可用的模型保持不变。")
    print("安装与模型自检完成。运行 bash start.sh 启动 API。")
    addresses()

if __name__ == "__main__":
    main()
