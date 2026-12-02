# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "numpy",
#     "pillow",
#     "spandrel",
#     "torch",
# ]
# ///
"""使用本机 PyTorch (MPS/CUDA/CPU) + spandrel + RealESRGAN 对视频序列帧做逐帧稳态超分。"""

import argparse
from pathlib import Path
import time
import numpy as np
from PIL import Image
import torch
from spandrel import ModelLoader


def parse_args() -> argparse.Namespace:
    """解析命令行参数，避免在脚本内硬编码本地路径。"""
    parser = argparse.ArgumentParser(description="对 PNG 序列帧执行分块羽化 RealESRGAN 超分并缩放到目标分辨率")
    parser.add_argument("--model", type=Path, required=True, help="RealESRGAN_x4plus.pth 权重文件路径")
    parser.add_argument("--in-dir", type=Path, required=True, help="输入序列帧目录（如 frames_720p）")
    parser.add_argument("--out-dir", type=Path, required=True, help="输出序列帧目录（如 frames_1080p）")
    parser.add_argument("--width", type=int, default=1080, help="目标输出宽度，默认 1080")
    parser.add_argument("--height", type=int, default=1920, help="目标输出高度，默认 1920")
    parser.add_argument(
        "--esrgan-weight",
        type=float,
        default=0.85,
        help="超分图与原图 Lanczos 基底的混合权重（0~1），默认 0.85 以兼顾锐度与肤质自然过渡",
    )
    parser.add_argument("--tile", type=int, default=640, help="分块推理边长，默认 640")
    parser.add_argument("--overlap", type=int, default=32, help="相邻分块重叠像素，默认 32")
    parser.add_argument("--pattern", type=str, default="frame_*.png", help="输入帧匹配通配符，默认 frame_*.png")
    return parser.parse_args()


def select_device() -> torch.device:
    """优先选择 Apple MPS，其次 CUDA，最后回退 CPU。"""
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def upscale_tiled(model, img_tensor: torch.Tensor, scale: int, tile: int, overlap: int) -> torch.Tensor:
    """分块羽化推理，避免显存峰值并消除拼接接缝。"""
    _, channels, height, width = img_tensor.shape
    out_h, out_w = height * scale, width * scale
    output = torch.zeros((1, channels, out_h, out_w), dtype=torch.float32, device=img_tensor.device)
    weight = torch.zeros((1, 1, out_h, out_w), dtype=torch.float32, device=img_tensor.device)

    step = max(1, tile - overlap)
    ys = list(range(0, height, step))
    xs = list(range(0, width, step))
    if ys[-1] + tile > height:
        ys[-1] = max(0, height - tile)
    if xs[-1] + tile > width:
        xs[-1] = max(0, width - tile)
    ys = sorted(set(ys))
    xs = sorted(set(xs))

    for y0 in ys:
        y1 = min(height, y0 + tile)
        for x0 in xs:
            x1 = min(width, x0 + tile)
            patch = img_tensor[:, :, y0:y1, x0:x1]
            with torch.inference_mode():
                pred = model(patch).float().clamp(0.0, 1.0)

            ph, pw = pred.shape[2], pred.shape[3]
            # 构造二维线性羽化权重，确保相邻分块重叠区平滑过渡
            wy = torch.ones(ph, dtype=torch.float32, device=img_tensor.device)
            wx = torch.ones(pw, dtype=torch.float32, device=img_tensor.device)
            feather = overlap * scale
            if feather > 0:
                ramp = torch.linspace(0.0, 1.0, feather, device=img_tensor.device)
                if y0 > 0:
                    wy[:feather] *= ramp
                if y1 < height:
                    wy[-feather:] *= ramp.flip(0)
                if x0 > 0:
                    wx[:feather] *= ramp
                if x1 < width:
                    wx[-feather:] *= ramp.flip(0)
            w2d = (wy[:, None] * wx[None, :])[None, None, :, :]

            output[:, :, y0 * scale : y1 * scale, x0 * scale : x1 * scale] += pred * w2d
            weight[:, :, y0 * scale : y1 * scale, x0 * scale : x1 * scale] += w2d

    return (output / weight.clamp(min=1e-6)).clamp(0.0, 1.0)


def main() -> None:
    args = parse_args()
    log_prefix = "[upscale_seq_mps 本地序列帧超分]"
    if not (0.0 <= args.esrgan_weight <= 1.0):
        raise ValueError(f"{log_prefix} --esrgan-weight 必须在 [0, 1] 范围内，当前值={args.esrgan_weight}")
    if args.tile <= args.overlap or args.overlap < 0:
        raise ValueError(f"{log_prefix} 分块参数无效：tile={args.tile}, overlap={args.overlap}")

    target_size = (args.width, args.height)
    device = select_device()
    use_half = device.type in {"mps", "cuda"}

    print(
        f"{log_prefix} 设备={device} 权重={args.model.name} 目标尺寸={target_size} 混合权重={args.esrgan_weight}",
        flush=True,
    )

    # 加载超分权重并在 GPU/MPS 上开启 FP16 推理加速
    descriptor = ModelLoader().load_from_file(str(args.model))
    scale = descriptor.scale
    model = descriptor.model.to(device).eval()
    if use_half:
        model = model.half()

    frames = sorted(args.in_dir.glob(args.pattern))
    total = len(frames)
    if total == 0:
        raise RuntimeError(f"{log_prefix} 输入目录未找到匹配 {args.pattern} 的序列帧: {args.in_dir}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    start_time = time.time()

    for idx, src_path in enumerate(frames, start=1):
        dst_path = args.out_dir / src_path.name
        if dst_path.exists():
            continue

        pil_src = Image.open(src_path).convert("RGB")
        arr = np.asarray(pil_src, dtype=np.float32) / 255.0
        dtype = torch.float16 if use_half else torch.float32
        tensor = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0).to(device=device, dtype=dtype)

        up_tensor = upscale_tiled(model, tensor, scale=scale, tile=args.tile, overlap=args.overlap)
        up_np = (up_tensor.squeeze(0).permute(1, 2, 0).cpu().numpy() * 255.0 + 0.5).clip(0, 255).astype(np.uint8)
        pil_up = Image.fromarray(up_np, mode="RGB").resize(target_size, Image.Resampling.LANCZOS)

        # 将 4x 超分后下采样的结果与原帧 Lanczos 缩放结果融合，降低高频闪烁并保持肤质柔和
        pil_base = pil_src.resize(target_size, Image.Resampling.LANCZOS)
        blended = (
            np.asarray(pil_up, dtype=np.float32) * args.esrgan_weight
            + np.asarray(pil_base, dtype=np.float32) * (1.0 - args.esrgan_weight)
            + 0.5
        ).clip(0, 255).astype(np.uint8)
        Image.fromarray(blended, mode="RGB").save(dst_path, format="PNG")

        if idx % 24 == 0 or idx == total:
            elapsed = time.time() - start_time
            fps = idx / max(elapsed, 1e-6)
            print(f"{log_prefix} 进度 {idx}/{total} ({elapsed:.1f}s, {fps:.2f} 帧/秒)", flush=True)

    print(f"{log_prefix} 全部 {total} 帧超分完成，总耗时 {time.time() - start_time:.1f}s", flush=True)


if __name__ == "__main__":
    main()
