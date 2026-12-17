"""Offline protocol tests using an injected recognizer. No model or downloads."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
import plistlib
from threading import Event, get_ident
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
from PIL import Image
from extract import ticket, table
import prepare
import server
import service
import settings

KEY = "only-for-local-protocol-test"
HEAD = {"X-API-Key": KEY}

def sample(fmt="PNG", orientation=False):
    buf = BytesIO()
    image = Image.new("RGB", (172, 66), "white")
    kwargs = {}
    if orientation:
        exif = image.getexif()
        exif[274] = 6
        kwargs["exif"] = exif
    image.save(buf, fmt, **kwargs)
    return buf.getvalue()

class Stub:
    def __init__(self):
        self.owner = get_ident()
        self.started, self.resume = Event(), Event()

    def run(self, img, task, limit):
        assert img.mode == "RGB" and get_ident() == self.owner
        if task == "formula":
            self.started.set()
            self.resume.wait(4)
        if task == "chart":
            raise RuntimeError("private error must never be returned")
        texts = {"ocr":"测试数字 0032.10",
                 "table":"<fcel>车号<fcel>净重<nl><fcel>冀A12345<fcel>032.10<nl>",
                 "ticket":"毛重：48,650 kg\n皮重 16.320 吨\n净重: 32330公斤"}
        return texts.get(task, "test"), min(limit, 45)

class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.app = server.create_app(lambda: (Stub(), "ms"), key=KEY)
        self.ctx = TestClient(self.app, client=("192.168.31.100", 50000))
        self.c = self.ctx.__enter__()
        self.addCleanup(self.ctx.__exit__, None, None, None)
        self.data = sample()

    def send(self, task="ocr", payload=None, headers=None, limit=4096):
        return self.c.post("/v1/ocr", files={"file": ("图.jpg", self.data if payload is None else payload, "image/jpeg")},
                           data={"task": task, "max_tokens": str(limit)}, headers=HEAD if headers is None else headers)

    def test_health_form_schema(self):
        self.assertEqual(self.c.get("/health").json()["status"], "ok")
        self.assertIn("本地文档识别", self.c.get("/").text)
        self.assertNotIn(KEY, self.c.get("/").text)
        schema = self.c.get("/openapi.json").json()
        self.assertIn("multipart/form-data", schema["paths"]["/v1/ocr"]["post"]["requestBody"]["content"])
        self.assertIn("X-API-Key", str(schema["components"]))

    def test_auth_first(self):
        self.assertEqual(self.send(headers={}).status_code, 401)
        self.assertEqual(self.send(headers={"X-API-Key":"wrong"}).status_code, 401)
        self.assertEqual(self.c.post("/v1/ocr", headers=HEAD).status_code, 422)
        self.assertEqual(self.c.post("/v1/ocr", headers={**HEAD,"Content-Length":"60000000"}).status_code, 413)
        self.assertEqual(self.c.post("/v1/ocr", headers=HEAD, content=iter([b"broken"])).status_code, 411)

    def test_external_ip(self):
        with TestClient(server.create_app(lambda: (Stub(), "ms"),key=KEY), client=("8.8.8.8",80)) as public:
            self.assertEqual(public.get("/health", headers={"X-Forwarded-For":"127.0.0.1"}).status_code, 403)

    def test_ocr(self):
        r = self.send()
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["text"],"测试数字 0032.10")

    def test_exif(self):
        self.assertEqual(self.send(payload=sample("JPEG",True)).json()["height"],172)

    def test_formats(self):
        for fmt in ("WEBP","HEIF"):
            with self.subTest(fmt=fmt):
                self.assertEqual(self.send(payload=sample(fmt)).status_code,200)

    def test_table(self):
        self.assertEqual(self.send("table").json()["rows"][1], ["冀A12345", "032.10"])

    def test_ticket(self):
        self.assertTrue(self.send("ticket").json()["weight_check_passed"])
        self.assertIsNone(self.send("ticket",limit=32).json()["weight_check_passed"])

    def test_bad_upload(self):
        self.assertEqual(self.send(payload=b"not a picture").status_code,415)
        self.assertEqual(self.send(payload=b"").status_code,400)
        self.assertEqual(self.send("unknown").status_code,422)
        self.assertEqual(self.send(limit=8193).status_code,422)
        with patch.object(server, "MAX_PIXELS", 10):
            self.assertEqual(self.send().status_code,413)
        with patch.object(server, "MAX_BYTES", 30):
            self.assertEqual(self.send().status_code,413)

    def test_busy(self):
        stub = self.app.state.engine
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.send,"formula")
            try:
                self.assertTrue(stub.started.wait(2))
                self.assertTrue(self.c.get("/health").json()["busy"])
                self.assertEqual(self.send().status_code,429)
            finally:
                stub.resume.set()
            self.assertEqual(pending.result().status_code,200)
        self.assertEqual(self.send().status_code,200)

    def test_recovery(self):
        r = self.send("chart")
        self.assertEqual(r.status_code,500)
        self.assertNotIn("private",r.text)
        self.assertEqual(self.send().status_code,200)

class HelperTests(unittest.TestCase):
    def test_rules(self):
        self.assertIsNone(ticket("毛重10\n皮重 5kg\n净重5kg")[1])
        self.assertIsNone(ticket("毛重10kg 毛重10kg 皮重5kg 净重5kg")[1])
        self.assertIsNone(ticket("毛重10.5kg\n皮重 0.2\n净重 10.3kg")[1])
        self.assertFalse(ticket("毛重 20kg 皮重10kg 净重11kg")[1])
        self.assertTrue(ticket("毛 重 0.023吨 皮重 3公斤 净重 20千克")[1])
        self.assertIsNone(ticket("毛重 20.Okg 皮重10kg 净重10kg")[1])

    def test_rows(self):
        rows,flags = table("<fcel>合计<lcel><nl><ecel><fcel>009<nl>")
        self.assertEqual(rows,[["合计",None],["","009"]])
        self.assertIn("merged_cells",flags)
        self.assertIsNone(table("text only")[0])
        self.assertIn("uneven_columns",table("<fcel>1<nl><fcel>2<ecel><nl>")[1])

    def test_launch_agent(self):
        cfg = plistlib.loads(plistlib.dumps(service.descriptor()))
        self.assertTrue(cfg["RunAtLoad"])
        self.assertNotIn(KEY,str(cfg))

    def test_key(self):
        with tempfile.TemporaryDirectory() as d, patch.object(settings,"KEY",Path(d)/".api-key"):
            settings.rotate_key()
            token = settings.api_key()
            self.assertEqual(settings.KEY.stat().st_mode & 0o777,0o600)
            settings.rotate_key()
            self.assertNotEqual(token,settings.api_key())

    def test_download_guard(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            for name in ("tokenizer.json","tokenizer_config.json","model.safetensors"):
                (path/name).write_text("placeholder")
            (path/"config.json").write_text('{"model_type":"paddleocr_vl"}')
            with self.assertRaises(ValueError):
                prepare.verify(path,prepare.HF_SHA)
            (path/"config.json").write_text('{"model_type":"paddleocr_vl","quantization":{"bits":4}}')
            with self.assertRaises(ValueError):
                prepare.verify(path)

if __name__ == "__main__":
    unittest.main()
