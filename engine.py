"""One resident MLX model. All its calls run on the same worker thread."""
import os
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

PROMPTS = {"ocr": "OCR:", "ticket": "OCR:", "table": "Table Recognition:",
           "chart": "Chart Recognition:", "formula": "Formula Recognition:",
           "seal": "Seal Recognition:", "spotting": "Spotting:"}

class Engine:
    def __init__(self, path):
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                          HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
        import mlx.core as mx
        if not mx.metal.is_available():
            raise RuntimeError("未找到 Metal。请检查原生 Apple Silicon 环境与 mlx-metal。")
        from mlx_vlm import load, generate
        from mlx_vlm.prompt_utils import apply_chat_template
        self.model, self.processor = load(str(path), trust_remote_code=False)
        self.generate = generate
        self.prompt = {key: apply_chat_template(self.processor, self.model.config, text, num_images=1)
                       for key, text in PROMPTS.items()}
        self.mx = mx

    def run(self, img, task, limit):
        result = self.generate(self.model, self.processor, self.prompt[task], image=[img],
                               max_tokens=limit, temperature=0.0, verbose=False,
                               skip_special_tokens=False)
        return result.text, int(result.generation_tokens)

def test_image():
    img = Image.new("RGB", (650, 160), "white")
    draw = ImageDraw.Draw(img)
    draw.text((42, 30), "12345.67 kg", font=ImageFont.load_default(size=84), fill="black")
    return img

def selftest(path):
    print("正在测试本地模型与 Metal 推理…", flush=True)
    engine = Engine(path)
    text, count = engine.run(test_image(), "ocr", 64)
    print("测试图文字  12345.67 kg")
    print("模型输出   ", repr(text), "  生成 token 数", count)
    if "12345.67" not in "".join(text.split()):
        raise RuntimeError("测试数字与输出不一致。请保留以上日志，并检查权重、依赖与模型来源。")
    print("本地推理自检通过。此项只检查模型能否识别测试数字。")

if __name__ == "__main__":
    selftest(Path(sys.argv[1]))
