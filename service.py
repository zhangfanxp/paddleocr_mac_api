"""Optional macOS LaunchAgent. Run as the logged-in user, without sudo."""
import argparse
import os
from pathlib import Path
import plistlib
import socket
import subprocess
import sys
from settings import ROOT, config, active, api_key, addresses

LABEL = "local.frank.paddleocr-mlx"
PLIST = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
LOG = ROOT / "logs"
def descriptor():
    return {"Label": LABEL,
            "ProgramArguments": [str(ROOT / ".venv/bin/python"), "-u", str(ROOT / "server.py")],
            "WorkingDirectory": str(ROOT), "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 30,
            "StandardOutPath": str(LOG / "out.log"), "StandardErrorPath": str(LOG / "error.log"),
            "EnvironmentVariables": {"HOME": str(Path.home()), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"}}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["install", "status", "restart", "uninstall"])
    task = p.parse_args().action
    if sys.platform != "darwin" or os.getuid() == 0:
        raise SystemExit("请用当前登录的 Mac 用户运行，不需要 sudo。")
    domain = f"gui/{os.getuid()}"
    name = domain + "/" + LABEL
    def launch(*args, strict=True, silent=False):
        return subprocess.run(["/bin/launchctl", *args], check=strict, capture_output=silent)
    if task == "status":
        raise SystemExit(launch("print", name, strict=False).returncode)
    if task == "restart":
        launch("kickstart", "-k", name)
        addresses()
        return
    if PLIST.exists() and plistlib.loads(PLIST.read_bytes()).get("WorkingDirectory") != str(ROOT):
        raise SystemExit(f"已存在另一安装目录的同名服务，请先核实 {PLIST}")
    loaded = launch("print", name, strict=False, silent=True).returncode == 0
    if task == "uninstall":
        if not PLIST.exists():
            raise SystemExit("未找到本项目的登录项。")
        if loaded:
            launch("bootout", name)
        PLIST.unlink()
        print("登录项已删除，模型和配置已保留。")
        return
    active()
    api_key()
    host, port = config()
    if loaded:
        raise SystemExit("服务已注册，修改配置后请使用 restart。")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError as exc:
            raise SystemExit(f"无法绑定地址，请先停止前台服务或修改配置。{exc}")
    os.umask(0o077)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG.mkdir(exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(descriptor()))
    launch("bootstrap", domain, str(PLIST))
    print("登录项已注册。请等待加载完成后访问 /health。")
    addresses()

if __name__ == "__main__":
    main()
