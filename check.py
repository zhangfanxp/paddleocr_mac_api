"""Check the running HTTP endpoint with a known string, without a user image."""
from io import BytesIO
import requests
from settings import api_key, config
from engine import test_image

def main():
    host, port = config()
    base = "http://{}:{}".format("127.0.0.1" if host == "0.0.0.0" else host, port)
    buf = BytesIO()
    test_image().save(buf, "PNG")
    with requests.Session() as client:
        client.trust_env = False
        health = client.get(base + "/health", timeout=10, allow_redirects=False)
        health.raise_for_status()
        print("服务状态", health.json())
        r = client.post(base + "/v1/ocr", headers={"X-API-Key":api_key()},
                        files={"file":("digits.png",buf.getvalue(),"image/png")},
                        data={"task":"ocr","max_tokens":"64"},
                        timeout=(10,300), allow_redirects=False)
        if r.status_code != 200:
            raise SystemExit(f"HTTP {r.status_code}  {r.text[:500]}")
        result = r.json()
        print("API 输出", repr(result["text"]), "耗时", result["elapsed_ms"], "ms")
        if "12345.67" not in "".join(result["text"].split()) or result["warnings"]:
            raise SystemExit("识别内容需要复核，预期数字为 12345.67。")
        print("通过：API 已验证密钥，并正确返回测试数字 12345.67。")

if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as e:
        raise SystemExit("连接失败，请先启动服务并等待模型加载完成。"+str(e))
