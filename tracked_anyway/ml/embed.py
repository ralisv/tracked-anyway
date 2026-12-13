# Runs in uv's gpu group, not the flake's Python
# pyright: reportMissingImports=false

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from tqdm import tqdm
from transformers import AutoImageProcessor, AutoModel

from tracked_anyway.ml.vlm import screened

MODEL, REVISION = "google/siglip2-so400m-patch16-512", "ceea1cba8130d8271436da4828633198c176a775"
GRAY = (128, 128, 128)


def halves(image: Image.Image) -> list[Image.Image]:
    w, h = image.size
    return [image.crop((0, 0, h, h)), image.crop((w - h, 0, w, h))] if w > h else [image, image]


def square(image: Image.Image) -> Image.Image:
    side = max(image.size)
    canvas = Image.new("RGB", (side, side), GRAY)
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


class Views(Dataset):
    """Per site: the screen's halves, the dialog, and the halves of the page without the dialog."""

    def __init__(self, rows: pd.DataFrame, raw: Path, processor) -> None:
        self.rows, self.raw, self.processor = rows, raw, processor

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int) -> torch.Tensor:
        site, (x, y, width, height) = self.rows.index[i], self.rows.iloc[i][["x", "y", "width", "height"]]
        screen = Image.open(self.raw / site / "reject" / "before.avif").convert("RGB")
        page, dialog = screen.copy(), Image.new("RGB", (screen.height, screen.height), GRAY)

        if pd.notna(x):
            left, top = max(0, int(x) - 16), max(0, int(y) - 16)
            right, bottom = min(screen.width, int(x + width) + 16), min(screen.height, int(y + height) + 16)

            if right > left and bottom > top:
                dialog = square(screen.crop((left, top, right, bottom)))
                page.paste(GRAY, (left, top, right, bottom))

        return self.processor(images=[*halves(screen), dialog, *halves(page)], return_tensors="pt")["pixel_values"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crawl", type=Path, required=True, help="the crawl's folder")
    ap.add_argument("--workers", type=int, default=16, help="processes decoding screenshots (default 16)")
    args = ap.parse_args()

    rows = screened(args.crawl)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoImageProcessor.from_pretrained(MODEL, revision=REVISION)
    model = AutoModel.from_pretrained(MODEL, revision=REVISION).eval().to(device)
    loader = DataLoader(Views(rows, args.crawl / "raw", processor), batch_size=32, num_workers=args.workers)
    parts = []

    with torch.inference_mode(), torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
        for batch in tqdm(loader, unit="batch"):  # sites x 5 images x channels x height x width
            features = model.get_image_features(pixel_values=batch.flatten(0, 1).to(device))
            features = getattr(features, "pooler_output", features)
            parts.append(torch.nn.functional.normalize(features.float(), dim=-1).reshape(len(batch), 5, -1).cpu())

    views = torch.cat(parts).numpy()  # screen halves, dialog, page halves
    vectors = np.hstack([views[:, 0:2].mean(axis=1), views[:, 2], views[:, 3:5].mean(axis=1)])
    (args.crawl / "ml").mkdir(exist_ok=True)
    np.savez(args.crawl / "ml" / "embeddings.npz", sites=rows.index.to_numpy(dtype=str), vectors=vectors)


if __name__ == "__main__":
    main()
