"""CLI for local or LAN upload. Dependency: requests."""
import argparse
import json
import os
from pathlib import Path
import sys
import requests

def main():
    p = argparse.ArgumentParser(description="将一张本地图片发给 Mac OCR 服务")
    p.add_argument("image", type=Path)
    p.add_argument("--url", default=os.getenv("OCR_BASE_URL", "http://127.0.0.1:7867"))
    p.add_argument("--task", default="ocr", choices=["ocr", "table", "ticket", "spotting", "seal", "formula", "chart"])
    p.add_argument("--max-tokens", type=int, default=4096)
    p.add_argument("--out", type=Path)
    opt = p.parse_args()
    key = os.environ.get("OCR_API_KEY", "").strip()
    if not key and opt.url.rstrip("/") in ("http://127.0.0.1:7867", "http://localhost:7867"):
        path = Path(__file__).with_name(".api-key")
        if path.is_file():
            key = path.read_text().strip()
    if not key:
        raise SystemExit("请先设置环境变量 OCR_API_KEY")
    if not opt.image.is_file():
        raise SystemExit("找不到文件：" + str(opt.image))
    if opt.out and opt.out.resolve() == opt.image.resolve():
        raise SystemExit("不能用输出覆盖源图片")
    try:
        with requests.Session() as session, opt.image.open("rb") as f:
            session.trust_env = False  # LAN only, bypass system HTTP proxies
            res = session.post(opt.url.rstrip("/") + "/v1/ocr",
                               headers={"X-API-Key": key},
                               data={"task": opt.task, "max_tokens": str(opt.max_tokens)},
                               files={"file": (opt.image.name, f, "application/octet-stream")},
                               timeout=(10, 300), allow_redirects=False)
        if res.status_code != 200:
            raise SystemExit(f"HTTP {res.status_code}  {res.text[:500]}")
        output = json.dumps(res.json(), ensure_ascii=False, indent=2)
    except requests.RequestException as exc:
        raise SystemExit("请求失败：" + str(exc)) from exc
    if opt.out:
        opt.out.write_text(output + "\n", encoding="utf-8")
        print("已保存", opt.out, file=sys.stderr)
    else:
        print(output)
if __name__ == "__main__":
    main()
