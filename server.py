"""Single-process, one inference thread, LAN-only OCR API."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from io import BytesIO
import logging
import os
import secrets
import time
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, Security, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import APIKeyHeader
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
import uvicorn

from engine import Engine
from extract import structured
from settings import ROOT, NAME, private_ip, active, api_key, config, addresses

register_heif_opener()
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 52_000_000
Task = Literal["ocr", "table", "ticket", "spotting", "seal", "formula", "chart"]
logger = logging.getLogger("uvicorn.error")
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def load_engine():
    path, meta = active()
    print("加载本地模型", path, flush=True)
    return Engine(path), meta["source"]

def decode(data):
    try:
        with Image.open(BytesIO(data)) as img:
            if img.format not in {"JPEG", "PNG", "WEBP", "HEIF", "HEIC"}:
                raise HTTPException(415, "支持 JPEG、PNG、WebP、HEIC/HEIF 单张图片")
            if img.width * img.height > MAX_PIXELS:
                raise HTTPException(413, "图片超过 5200 万像素，请裁剪")
            if min(img.size) < 16 or max(img.size) > 100 * min(img.size):
                raise HTTPException(422, "请检查图片尺寸或长宽比")
            if getattr(img, "n_frames", 1) > 1:
                raise HTTPException(415, "请上传单张静态图片")
            fixed = ImageOps.exif_transpose(img)
            if fixed.mode in ("RGBA", "LA") or "transparency" in fixed.info:
                alpha = fixed.convert("RGBA")
                base = Image.new("RGB", alpha.size, "white")
                base.paste(alpha, mask=alpha.getchannel("A"))
                return base
            return fixed.convert("RGB")
    except Image.DecompressionBombError as e:
        raise HTTPException(413, "图片像素过多") from e
    except HTTPException:
        raise
    except (OSError, ValueError, SyntaxError, EOFError, OverflowError, RuntimeError) as e:
        raise HTTPException(415, "图片损坏或格式不支持，请尝试转为 JPEG 或 PNG") from e

def process(engine, payload, task, max_tokens):
    start = time.perf_counter()
    with decode(payload) as img:
        width, height = img.size
        text, count = engine.run(img, task, max_tokens)
    truncated = count >= max_tokens
    extras, warnings = structured(task, text, truncated)
    return {"model": NAME, "task": task, "text": text, **extras,
            "width": width, "height": height, "generation_tokens": count,
            "possibly_truncated": truncated, "warnings": warnings,
            "elapsed_ms": round((time.perf_counter() - start) * 1000)}

def create_app(factory=load_engine, key=None):
    token = (api_key() if key is None else key).encode("ascii")
    if len(token) < 24:
        raise RuntimeError("密钥长度不足")

    @asynccontextmanager
    async def lifespan(app):
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx") as pool:
            app.state.pool = pool
            loop = asyncio.get_running_loop()
            app.state.engine, app.state.source = await loop.run_in_executor(pool, factory)
            app.state.job = None
            yield
            app.state.engine = None

    app = FastAPI(title="Mac OCR API", version="1.0.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    def busy():
        job = app.state.job
        return job is not None and not job.done()

    @app.middleware("http")
    async def guard(request, call_next):
        if request.client is None or not private_ip(request.client.host):
            return JSONResponse({"detail": "仅允许本机与局域网 IPv4"}, status_code=403)
        if request.method == "POST":
            supplied = request.headers.get("X-API-Key", "").encode("utf8")
            if not secrets.compare_digest(supplied, token):
                return JSONResponse({"detail": "缺少密钥或密钥错误"}, status_code=401)
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 12:
                return JSONResponse({"detail": "需要有效的 Content-Length，请不要分块上传"}, status_code=411)
            if int(length) > MAX_BYTES + 65536:
                return JSONResponse({"detail": "上传请求过大，请将图片压缩到 20 MiB 内"}, status_code=413)
            if busy():
                return JSONResponse({"detail": "模型忙，请稍后重试"}, status_code=429,
                                    headers={"Retry-After": "2"})
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def homepage():
        return (ROOT / "index.html").read_text(encoding="utf-8")

    @app.get("/health")
    async def health():
        return {"status": "ok", "model": NAME, "source": app.state.source, "busy": busy()}

    @app.post("/v1/ocr", summary="识别一张文档或表格图片")
    async def recognize(
        file: Annotated[UploadFile, File(description="单张 JPEG、PNG、WebP、HEIC/HEIF，最多 20 MiB")],
        task: Annotated[Task, Form()] = "ocr",
        max_tokens: Annotated[int, Form(ge=32, le=8192)] = 4096,
        _key: str | None = Security(key_header),
    ):
        # Check here as well so future refactors cannot bypass the early middleware check.
        if not secrets.compare_digest((_key or "").encode("utf8"), token):
            raise HTTPException(401, "密钥无效")
        try:
            payload = await file.read(MAX_BYTES + 1)
        finally:
            await file.close()
        if not payload:
            raise HTTPException(400, "没有收到图片内容")
        if len(payload) > MAX_BYTES:
            raise HTTPException(413, "图片超过 20 MiB")
        if busy():
            raise HTTPException(429, "模型忙，请稍后重试", headers={"Retry-After": "2"})
        loop = asyncio.get_running_loop()
        job = loop.run_in_executor(app.state.pool, process, app.state.engine, payload, task, max_tokens)
        app.state.job = job
        try:
            return await asyncio.shield(job)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("识别失败，异常类型 %s", type(exc).__name__)
            raise HTTPException(500, "推理失败，请检查服务日志并尝试裁剪图片") from exc
    return app

if __name__ == "__main__":
    os.umask(0o077)
    host, port = config()
    addresses()
    uvicorn.run(create_app(), host=host, port=port, workers=1, access_log=False,
                proxy_headers=False, server_header=False, limit_concurrency=24,
                ws="none")
