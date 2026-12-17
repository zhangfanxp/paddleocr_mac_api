# PaddleOCR-VL-1.8 BF16 局域网 API 部署手册

适用设备为 Apple Silicon Mac，按 M5、16 GB 统一内存、macOS 26、原生 arm64 和 Python 3.12 准备。项目版本 v1.01。单台 Mac 同时提供手机测试页和 HTTP 接口。其他电脑只需访问服务，无需安装 MLX 或下载权重。

## 一、首次安装

### 1. 准备目录

把压缩包保存到“下载”文件夹。在 Mac 终端里运行下面的命令，项目将放在个人目录中，后面配置登录自启也使用这个位置。首次部署请使用空闲的目录，避免混用旧项目。

```bash
uname -m
sw_vers -productVersion
df -h "$HOME"
cd "$HOME"
unzip -n "$HOME/Downloads/paddleocr-mac-api.zip" -d "$HOME"
cd "$HOME/paddleocr-mac-api"
ls
```

第一条命令应输出 `arm64`。若为 `x86_64`，先退出通过 Rosetta 运行的终端，使用原生终端。建议至少预留 10 GB 可用空间，包含 Python、依赖、下载缓存和转换所需的临时文件。无需 CUDA、PyTorch 或独立安装 PaddlePaddle。

如果 Safari 已自动解压，在访达中把解压后的 `paddleocr-mac-api` 文件夹移到个人目录，直接执行 `cd "$HOME/paddleocr-mac-api"`。如果放在其他目录，后续命令相应替换路径。不要把登录自启项目长期放在下载目录中。

### 2. 安装 uv

```bash
uv --version
```

如果已经安装并能正常输出版本，直接进入下一步。没有安装时使用 uv 官方安装程序。

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv --version
```

### 3. 选择模型下载方式

**推荐首次执行下面这一条命令**。首选魔搭，在原始权重下载、校验、转换或模型自检未通过时，自动改试指定的 Hugging Face MLX 仓库。无需依次运行三种方式。

```bash
cd "$HOME/paddleocr-mac-api"
bash setup.sh
```

| 命令 | 权重来源 | 适用情况 |
|---|---|---|
| `bash setup.sh` | 首次魔搭优先，失败后试 HF | 推荐。重复运行时优先复用当前模型 |
| `bash setup.sh ms` | 只使用 [ModelScope 飞桨原始权重](https://modelscope.cn/models/PaddlePaddle/PaddleOCR-VL-1.8) | 下载约 1.92 GB，Mac 本地转换 MLX BF16，同时保留原始权重 |
| `bash setup.sh hf` | 只使用 [mlx-community 转换仓库](https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-bf16) | 直接下载约 1.81 GB 的指定 MLX 成品，跳过转换 |

“只使用魔搭”约束的是模型来源。首次安装 Python 和依赖仍需连接各自的软件源。魔搭上已确认的是飞桨源模型，尚未核实同名 MLX 成品镜像。两条路线使用相同模型架构和 BF16 精度，本地转换文件和社区打包文件的二进制内容可能不同。如果要求与指定 Hugging Face 仓库逐字节一致，请选择 `hf`。

安装脚本会创建独立的 `.venv`，安装固定版本依赖，生成随机密钥，下载并校验模型，最后真正执行一次 Metal 推理，识别内存中的测试数字 `12345.67`。未通过自检的模型不会被设置为当前模型。单次自检只说明测试数字可识别。

主要依赖是 `mlx==0.32.5`、`mlx-vlm==0.8.2`、`transformers==5.25.0`。依赖版本保存在 `requirements-macos-arm64.lock`。若需要分步执行，可用以下命令**代替**安装脚本，先准备环境再单独下载。所有命令均在项目根目录执行。

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt -c requirements-macos-arm64.lock
uv pip check --python .venv/bin/python
.venv/bin/python -u prepare.py ms
```

`prepare.py ms` 通过 ModelScope SDK 的 `snapshot_download` 下载原始模型，核对官方源权重 SHA-256，再调用 `mlx_vlm.convert --hf-path 本地源目录 --mlx-path 临时输出目录 --dtype bfloat16`。不启用量化。手工分步执行时，若魔搭下载失败，使用 `.venv/bin/python -u prepare.py hf` 获取成品。

| 文件或目录 | 内容 |
|---|---|
| `models/PaddleOCR-VL-1.8-original/` | 魔搭原始模型，转换后保留 |
| `models/PaddleOCR-VL-1.8-bf16-ms/` | 魔搭原始权重在 Mac 上转换的 MLX 模型 |
| `models/PaddleOCR-VL-1.8-bf16/` | Hugging Face 直接下载的成品 |
| `models/active.json` | 当前启用的来源和校验值，使用哪条路径就只加载哪份权重 |
| `config.json` | 服务绑定地址和端口 |
| `.api-key` | 仅当前用户可读写的服务密钥，禁止提交到 Git 或发到公共群 |

安装后查看来源与密钥。

```bash
cat models/active.json
cat .api-key
```

`source` 为 `ms` 表示本地转换，`hf` 表示社区成品。可在服务停止后执行 `bash setup.sh hf` 或 `bash setup.sh ms` 切换。平时启动不需要重新安装或重新下载。

## 二、启动和验收

### 1. 在终端 A 前台启动

```bash
cd "$HOME/paddleocr-mac-api"
bash start.sh
```

等终端显示 `Application startup complete` 和 Uvicorn 地址后再测试。前台模式需要保持该终端打开。按 Control+C 停止。模型只加载一次，推理阶段读取本地文件。

默认监听 `0.0.0.0:7867`。这是服务绑定地址。其他软件应使用 Mac 的实际内网 IPv4，例如 `192.168.31.100`。不要将示例 IP 当成你 Mac 的真实地址。

### 2. 在终端 B 自检

```bash
cd "$HOME/paddleocr-mac-api"
curl --noproxy '*' -fsS http://127.0.0.1:7867/health
.venv/bin/python check.py
.venv/bin/python settings.py
```

`/health` 返回 `status=ok` 代表模型已完成加载。`check.py` 会自动读取当前配置和密钥，发送一张带 `12345.67 kg` 的测试图到 API，检查结果并打印处理时间。`settings.py` 列出本机网卡地址。使用有线网或 Wi-Fi 对应的地址，避开 VPN 的虚拟网卡。若已指定单独 IP 绑定，仅能通过该 IP 访问。

### 3. 手机或其他电脑测试

1. 手机连接与 Mac 互通的局域网。在 Mac 终端用 `cat .api-key` 查看密钥，也可执行 `pbcopy < .api-key` 复制到本机剪贴板。
2. 在手机浏览器打开类似 `http://192.168.31.100:7867/` 的地址，输入密钥。手机系统提供的文件选择菜单通常可以拍照或选择相册图片。
3. 选“普通文字”“地磅单”或“Excel 表格”，提交后查看结果。浏览器页面可下载 JSON。页面未将密钥写入本地存储。
4. 可先从另一台电脑访问下面的健康检查，再测试上传。

```bash
export OCR_BASE_URL="http://192.168.31.100:7867"
curl --noproxy '*' -fsS "$OCR_BASE_URL/health"
```

**局域网设置**　如果 Mac 弹出传入连接请求，请只允许该服务使用的 Python 接收传入连接。也可前往“系统设置 → 网络 → 防火墙 → 选项”检查。没有必要关闭防火墙。若网络中有访客 Wi-Fi、无线客户端隔离或不同 VLAN，需要保证两台设备之间可以访问 TCP 7867。建议在路由器为 Mac 保留 DHCP 地址，避免其他软件保存的地址失效。

## 三、软件接入规范

| 方法与路径 | 鉴权 | 用途 |
|---|---|---|
| `GET /` | 无 | 本地测试页，发送识别请求仍需密钥 |
| `GET /health` | 无 | 读取模型来源与忙闲状态 |
| `GET /openapi.json` | 无 | 获取接口定义，可导入 Apifox 或 Postman |
| `POST /v1/ocr` | `X-API-Key` 请求头 | 每次识别一张图片，返回 JSON |

**请求格式**　`multipart/form-data`。请让 HTTP 客户端生成 boundary 和 `Content-Length`。不使用分块传输。服务不接受远程图片 URL、服务器文件路径、PDF、原始 Excel 文件或 Base64 JSON。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `file` | File | 是 | 单张 JPEG、PNG、WebP、HEIC/HEIF，最多 20 MiB、5200 万像素 |
| `task` | Text | 否 | 默认 `ocr` |
| `max_tokens` | 整数文本 | 否 | 32～8192，默认 4096，密集表格可用 8192 |

| task | 建议输入 | 返回内容 |
|---|---|---|
| `ocr` | 普通单据、文本 | `text` 原文 |
| `ticket` | 印有毛重、皮重、净重的中文磅单 | `text`、`weights` 和 `weight_check_passed` |
| `table` | 裁剪到表格范围的 Excel 截图或照片 | `text` 原始 OTSL 标记，能解析时提供 `rows` 二维数组 |
| `spotting` | 需要位置的文字图片 | `text` 中包含模型生成的定位标记，未换算成像素 |
| `formula` | 单个公式 | 模型输出的公式文本 |
| `chart` | 统计图 | 模型输出的图表数据文本 |
| `seal` | 印章局部 | 模型输出的印章文字 |

### 1. 在 Mac 本机使用 curl

把图片路径替换成真实路径。项目不附客户照片。

```bash
cd "$HOME/paddleocr-mac-api"
export OCR_BASE_URL="http://127.0.0.1:7867"
export OCR_API_KEY="$(cat .api-key)"

curl --noproxy '*' -sS "$OCR_BASE_URL/v1/ocr" \
  -H "X-API-Key: $OCR_API_KEY" \
  -F "file=@$HOME/Downloads/ticket.jpg" \
  -F "task=ticket"
```

### 2. 在局域网另一台电脑调用

在调用端用实际 Mac IP 设置环境变量。以下密钥输入方式适用于 bash 和 zsh，不会把真实密钥写进命令历史。请从 Mac 读取密钥后再粘贴。

```bash
export OCR_BASE_URL="http://192.168.31.100:7867"
printf '请输入 Mac 服务密钥 '
read -rs OCR_API_KEY
echo
export OCR_API_KEY

curl --noproxy '*' -sS "$OCR_BASE_URL/v1/ocr" \
  -H "X-API-Key: $OCR_API_KEY" \
  -F "file=@./excel.png" \
  -F "task=table" \
  -F "max_tokens=8192"
```

### 3. Python 调用

项目自带 `client.py`。在 Mac 项目目录调用时，若使用默认本机地址，则可以自动读取 `.api-key`。

```bash
.venv/bin/python client.py "$HOME/Downloads/ticket.jpg" --task ticket
.venv/bin/python client.py "$HOME/Downloads/excel.png" --task table --max-tokens 8192 --out result.json
```

其他电脑只需复制 `client.py`，设置上面的两个环境变量，再用 `uv run --with requests client.py ./ticket.jpg --task ticket`。接入已有 Python 应用可以使用以下代码。

```python
import os
import requests

with requests.Session() as client, open("ticket.jpg", "rb") as file:
    client.trust_env = False
    resp = client.post(
        os.environ["OCR_BASE_URL"].rstrip("/") + "/v1/ocr",
        headers={"X-API-Key": os.environ["OCR_API_KEY"]},
        files={"file": ("ticket.jpg", file, "image/jpeg")},
        data={"task": "ticket", "max_tokens": "4096"},
        timeout=(10, 300),
        allow_redirects=False,
    )
    resp.raise_for_status()
    data = resp.json()
    print(data["text"])
    print(data.get("weights"), data.get("weight_check_passed"))
    print(data["warnings"])
```

### 4. Node.js 和 Next.js 调用

已设置两个环境变量时，复制 `client.mjs` 到 Node.js 20 或更高版本的机器，无需安装 npm 包。

```bash
node client.mjs ./excel.png table
node client.mjs ./ticket.jpg ticket
```

Next.js 推荐由服务端 Route Handler 发起 OCR 请求。把地址和密钥保存在服务端私有环境变量中，避免使用 `NEXT_PUBLIC_` 前缀。以下函数接收浏览器上传的 File 对象，放在已完成用户鉴权的 Node.js 服务端调用。

```javascript
export async function recognize(file, task = "ocr") {
  const form = new FormData()
  form.set("file", file, file.name)
  form.set("task", task)
  form.set("max_tokens", task === "table" ? "8192" : "4096")
  const res = await fetch(process.env.OCR_BASE_URL + "/v1/ocr", {
    method: "POST",
    headers: { "X-API-Key": process.env.OCR_API_KEY },
    body: form,
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(300000)
  })
  if (!res.ok) throw new Error("OCR HTTP " + res.status)
  return await res.json()
}
```

调用端所在的服务器必须能访问 Mac 内网 IP。如果 Next.js 部署在云端，需要先建立到该局域网的受控网络连接。服务默认未启用跨域访问，第三方网页应通过自己的后端接入。

### 5. 响应示例与自动录入边界

以下是说明接口格式的示例数据，耗时和 token 数为示意。

```json
{
  "model": "PaddleOCR-VL-1.8-bf16",
  "task": "ticket",
  "text": "毛重：48,650 kg\n皮重 16.320 吨\n净重: 32330公斤",
  "weights": {
    "gross": {"value": "48650", "unit": "kg"},
    "tare": {"value": "16.320", "unit": "t"},
    "net": {"value": "32330", "unit": "kg"}
  },
  "weight_check_passed": true,
  "width": 1200,
  "height": 900,
  "generation_tokens": 45,
  "possibly_truncated": false,
  "warnings": [],
  "elapsed_ms": 1000
}
```

- `ticket` 在 OCR 原文里按明确的中文标签提取重量。支持“毛重 48650 kg”“皮重 16.320 吨”“净重 32330 公斤”等同一行且单位紧跟数字的形式。若单位只出现在表头、表格分成多列、标签重复或数字模糊，相关字段可能为 `null`。车牌、货名、磅单编号等仍保留在原文中，当前没有固定模板提取。
- 数值以字符串返回，保留小数位。校验使用十进制计算，将吨和千克统一后判断毛重减皮重是否严格等于净重。`false` 表示不符，`null` 表示条件不足、截断或无法判断。磅单另有扣重、扣水、折算时需按实际规则另行处理。相等也不能排除多个字段同时识别出错。
- `table` 直接读取 `rows`，例如 `[["车号","净重"],["冀A12345","032.10"]]`。保留前导零，空单元格为 `""`，合并单元格占位为 `null`。无法还原时 `rows` 为 `null`，保留 `text` 供排查。表格不会自动导入数据库。
- `warnings` 可能包含 `empty_output`、`possible_truncation`、`table_unparsed`、`merged_cells`、`uneven_columns`、`missing_final_row_marker`、`weights_incomplete` 或 `weight_mismatch`。只要存在警告、缺字段、行列数异常或 `possibly_truncated=true`，建议转人工复核。
- 服务做了 EXIF 方向修正和透明背景处理。当前提供单个视觉识别模型，没有加载 PP-DocLayoutV4 整页版面矫正或 PP-OCRv6 二次识别。拍摄时尽量正对屏幕或票据，裁掉工具栏与无关背景。密集表格分段拍摄并重复保留表头。若能取得 Excel 原文件，优先直接读取单元格。

## 四、长期运行和维护

### 1. 登录后自动启动

先在终端 A 按 Control+C 停掉前台进程。项目路径确认固定后，再按当前用户安装 LaunchAgent。请勿使用 sudo。

```bash
cd "$HOME/paddleocr-mac-api"
.venv/bin/python service.py install
.venv/bin/python service.py status
```

等模型加载后再运行 `.venv/bin/python check.py`。此服务在该 Mac 用户登录后启动，注销后停止。Mac 进入系统睡眠也会影响局域网访问。若作为常驻服务器，建议使用持续供电的 Mac mini，并按需调整睡眠设置。

```bash
# 查看日志，按 Control+C 退出日志查看
tail -n 60 logs/error.log logs/out.log

# 修改端口、切换模型或轮换密钥后重启已注册的服务
.venv/bin/python service.py restart

# 停止并移除登录项，保留项目、模型与配置
.venv/bin/python service.py uninstall
```

### 2. 修改端口和密钥

编辑 `config.json` 后重启服务。只需要本机测试时，可将 `host` 改为 `127.0.0.1`。需要仅开放某一网卡时，使用该网卡固定的内网 IPv4。默认配置如下。

```json
{
  "host": "0.0.0.0",
  "port": 7867
}
```

更换密钥时运行下面第一条命令，随后重启并把新密钥同步给合法调用端。请勿把整份部署后的项目目录发给其他人。

```bash
.venv/bin/python settings.py rotate
cat .api-key
```

服务默认只允许 IPv4 回环地址及 10/8、172.16/12、192.168/16 私网来源，不信任转发头。使用 HTTP 时图片及密钥在网络中为明文，仅适用于受信局域网。避免路由器端口映射、公网隧道或把服务暴露给访客网络。需要跨不可信网络时应另行配置加密通道和访问控制。

服务不主动保存上传原图和识别结果，框架处理较大上传时可能使用临时文件。前端“保存 JSON”由浏览器写入调用者设备。模型单进程单请求执行，忙时返回 429，请调用端排队，避免并行启动多个工作进程重复加载权重。

## 五、故障排查

| 现象 | 处理 |
|---|---|
| `uv: command not found` | 按第一节安装 uv，重新打开终端或加入 `$HOME/.local/bin` |
| 依赖安装超时 | 检查代理和 Python 软件源。可先单独运行 `uv python install 3.12`，再重跑安装 |
| 魔搭无法下载、转换失败或校验值变化 | 重试 `bash setup.sh ms`，也可以执行 `bash setup.sh hf`。保留校验，不要把源权重直接塞到成品目录 |
| HF 下载异常 | 检查网络。若怀疑 Xet 下载故障，可试 `HF_HUB_DISABLE_XET=1 bash setup.sh hf` |
| 本地缓存校验失败 | 停止服务，将提示的异常模型目录改名备份，再按对应来源安装。不要删除其他可用模型 |
| 自检失败 | 查看打印的期望值、模型输出和异常。核对 `uname -m`、`.venv/bin/python -V`、`uv pip check --python .venv/bin/python`，再用另一来源试验 |
| 端口占用 | `lsof -nP -iTCP:7867 -sTCP:LISTEN` 检查是否已启动过，或换端口并同步调用端 |
| 本机正常，手机无法连接 | 查看 `.venv/bin/python settings.py`、防火墙、Wi-Fi 隔离、VPN、调用端代理。其他设备不要填 `127.0.0.1` |
| HTTP 401 / 403 | 401 检查请求头和当前密钥。403 检查客户端是否来自允许的私网 IPv4 |
| HTTP 411 / 413 / 415 | 依次检查 Content-Length、图片大小和像素、实际文件格式 |
| HTTP 422 | 检查 File 字段名、任务值、token 上限或图片尺寸 |
| HTTP 429 | 当前有任务，请稍后重试，响应头 `Retry-After` 为 2 秒 |
| HTTP 500 或终端进程退出 | 查看终端或 `logs/error.log`，关闭其他大模型，缩小识别区域并降低输出上限，再跑 `check.py` |
| 表格末尾不全 | 尝试 `max_tokens=8192`。若仍不完整，按行分段裁图后分别识别，保留每段表头 |

## 六、验证范围与资料

已在 Linux 环境完成 macOS 26 ARM64、Python 3.12 的软件包依赖解析与二进制包安装预演。使用模拟推理测试了 HTTP 接口、鉴权、错误响应、图片解码、并发保护、表格与重量规则，同时用 curl、Python 和 Node.js 连接了测试服务。实际权重下载、Metal 推理速度、Mac 登录自启、真实局域网和样本精度需在目标 Mac 上验证。项目的 `.venv/bin/python -m unittest -v` 运行离线协议测试，`.venv/bin/python check.py` 验证已启动的真实 API，两者用途不同。

- [ModelScope 原始模型](https://modelscope.cn/models/PaddlePaddle/PaddleOCR-VL-1.8)
- [MLX BF16 模型卡与任务提示词](https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-bf16)
- [飞桨官方权重 SHA-256](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8/blob/main/model.safetensors)
- [MLX 成品权重 SHA-256](https://huggingface.co/mlx-community/PaddleOCR-VL-1.8-bf16/blob/main/model.safetensors)
- [MLX-VLM 0.8.2](https://pypi.org/project/mlx-vlm/0.8.2/) · [uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)
- [飞桨整页解析与区域识别的区别](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8)
