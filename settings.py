"""All paths are anchored to the install directory, including under launchd."""
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
ACTIVE = MODELS / "active.json"
KEY = ROOT / ".api-key"
CONFIG = ROOT / "config.json"
NAME = "PaddleOCR-VL-1.8-bf16"
DIRS = {"ms": MODELS / (NAME + "-ms"), "hf": MODELS / NAME}
NETWORKS = [ipaddress.ip_network(x) for x in ("127.0.0.0/8", "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]

def private_ip(s):
    try:
        ip = ipaddress.ip_address(s)
        return any(ip in n for n in NETWORKS)
    except ValueError:
        return False

def init_config():
    if not CONFIG.exists():
        CONFIG.write_text('{\n  "host": "0.0.0.0",\n  "port": 7867\n}\n')
    if not KEY.exists():
        rotate_key()
    KEY.chmod(0o600)
    config()
    api_key()

def rotate_key():
    temp = KEY.with_suffix(".new")
    with temp.open("w") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(secrets.token_urlsafe(32) + "\n")
    os.replace(temp, KEY)

def config():
    data = json.loads(CONFIG.read_text())
    host, port = data["host"], data["port"]
    if host != "0.0.0.0" and not private_ip(host):
        raise ValueError("host 请使用本机内网 IPv4、127.0.0.1 或 0.0.0.0")
    if type(port) != int or not 1024 <= port <= 65535:
        raise ValueError("port 需要是 1024～65535 的整数")
    return host, port

def api_key():
    key = KEY.read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{24,128}", key):
        raise ValueError("请检查 .api-key，建议用 settings.py rotate 重新生成")
    return key

def active():
    meta = json.loads(ACTIVE.read_text(encoding="utf8"))
    path = DIRS[meta["source"]]
    if not (path / "model.safetensors").is_file():
        raise RuntimeError("本地权重缺失，请运行 bash setup.sh")
    return path, meta

def addresses():
    host, port = config()
    if host == "0.0.0.0":
        print(f"本机地址  http://127.0.0.1:{port}/")
        try:
            output = subprocess.check_output(["/sbin/ifconfig"], text=True)
        except (OSError, subprocess.CalledProcessError):
            output = ""
        for block in re.split(r"(?m)^(?=\w+:\s)", output):
            for ip in re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)\b", block):
                if private_ip(ip) and not ip.startswith("127."):
                    print(f"网络地址  http://{ip}:{port}/  ({block.split(':')[0]})")
    else:
        print(f"服务地址  http://{host}:{port}/")
    print("请选择与调用端同一局域网的网卡地址。读取密钥请运行 cat .api-key")

if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["rotate"]:
        rotate_key()
        print("已更新 .api-key，请重启服务并同步客户端。")
    else:
        addresses()
