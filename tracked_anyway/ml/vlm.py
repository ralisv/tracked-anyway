# Runs in uv's gpu group, not the flake's Python
# pyright: reportMissingImports=false

import argparse
import base64
import io
import json
import math
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, get_args

import pandas as pd
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, ValidationError
from tqdm import tqdm

MODEL, REVISION = "Qwen/Qwen3.8-27B-FP8", "c3a462cc3d38cf351f3b26cbd763469eeb74ef81"
SCREEN = 1080  # the screenshots' viewport height


class Answers(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site_kind: Literal[
        "news or magazine", "online shop", "company or services", "government or public institution",
        "blog or personal", "community or forum", "entertainment or media", "education", "health", "sports",
        "travel", "real estate", "cars", "gambling", "adult", "other",
    ]  # fmt: skip
    operator: Literal[
        "public sector", "large company or media house", "small business", "individual", "non-profit", "unclear"
    ]
    look: Literal["modern and professional", "simple or template-based", "outdated"]
    video_player: bool
    chat_widget: bool
    social_media_links: bool
    image_slider: bool
    ad_banners: bool
    newsletter_signup: bool
    product_prices: bool
    login_or_account: bool
    dialog_position: Literal["bottom banner", "top banner", "centered window", "corner box", "no dialog visible"]
    reject_button_on_first_screen: bool
    settings_button_on_first_screen: bool
    accept_more_prominent_than_reject: bool
    offers_paid_alternative: bool


OPTIONS = {name: " | ".join(get_args(field.annotation)) for name, field in Answers.model_fields.items()}
ELEMENTS = ", ".join(list(Answers.model_fields)[3:11])  # the yes/no questions on what the page shows
PROMPT = Path(__file__).with_name("prompt.txt").read_text().strip().format(elements=ELEMENTS, **OPTIONS)


def screened(crawl: Path) -> pd.DataFrame:
    """Sites with both screenshots before the choice, and their cookie dialog's box (none without a dialog)."""
    shots = sorted(
        path.parent.parent.name
        for path in (crawl / "raw").glob("*/reject/before-full.avif")
        if path.with_name("before.avif").exists()
    )
    dialogs = pd.read_parquet(
        crawl / "tables" / "dialogs.parquet",
        columns=["site", "screen", "x", "y", "width", "height"],
        filters=[("choice", "=", "reject"), ("order", "=", 0), ("screen", "in", ["before", "step-0"])],
    )
    dialogs = dialogs.sort_values("screen").drop_duplicates("site").set_index("site")
    return dialogs.filter(items=["x", "y", "width", "height"]).reindex(shots)


def data_url(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def images(shots: Path, box: Sequence[float]) -> list[Image.Image]:
    """The screen, the full page in parts of 3 screens, and the dialog's crop (unless missing or a sliver)."""
    screen, full = Image.open(shots / "before.avif"), Image.open(shots / "before-full.avif")
    tops = [top for top in (0, 3 * SCREEN) if top < full.height - SCREEN // 4]
    parts = [full.crop((0, top, full.width, min(full.height, top + 3 * SCREEN))) for top in tops]
    pictures = [ImageOps.contain(screen, (1280, screen.height)), *(ImageOps.contain(p, (768, p.height)) for p in parts)]
    x, y, width, height = box

    if not math.isnan(x):
        left, top = max(0, int(x)), max(0, int(y))
        right, bottom = min(screen.width, int(x + width)), min(screen.height, int(y + height))

        if min(right - left, bottom - top) >= 32:
            dialog = screen.crop((left, top, right, bottom))
            pictures.append(ImageOps.contain(dialog, (1024, 1024)) if max(dialog.size) > 1024 else dialog)

    return pictures


def chat(shots: Path, box: Sequence[float]) -> list[dict]:
    pictures = [{"type": "image_url", "image_url": {"url": data_url(image)}} for image in images(shots, box)]
    return [{"role": "user", "content": [*pictures, {"type": "text", "text": PROMPT}]}]


def parse(text: str) -> dict:
    try:
        return Answers.model_validate_json(text).model_dump()
    except ValidationError:
        return {"error": text[:500]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--crawl", type=Path, required=True, help="the crawl's folder")
    ap.add_argument("--limit", type=int, help="only the first N sites (in a fixed random order)")
    ap.add_argument("--batch", type=int, default=128, help="sites per batch (default 128)")
    args = ap.parse_args()

    os.environ.setdefault("VLLM_USE_DEEP_GEMM", "0")  # its kernels need CUDA headers
    from vllm import LLM, SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    rows = screened(args.crawl).sample(frac=1, random_state=0)
    rows = rows.head(args.limit) if args.limit else rows
    (args.crawl / "ml").mkdir(exist_ok=True)
    out = args.crawl / "ml" / "answers.jsonl"
    done = {json.loads(line)["site"] for line in out.open()} if out.exists() else set()
    todo = rows[~rows.index.isin(list(done))]

    llm = LLM(
        MODEL, revision=REVISION, max_model_len=24576, limit_mm_per_prompt={"image": 4}, gpu_memory_utilization=0.85
    )
    schema = StructuredOutputsParams(json=Answers.model_json_schema())
    params = SamplingParams(temperature=0, max_tokens=512, structured_outputs=schema)

    with tqdm(total=len(rows), initial=len(rows) - len(todo), unit="site") as progress:
        for start in range(0, len(todo), args.batch):
            chunk = todo.iloc[start : start + args.batch]
            chats = [chat(args.crawl / "raw" / site / "reject", box) for site, *box in chunk.itertuples()]
            outputs = llm.chat(chats, params, chat_template_kwargs={"enable_thinking": False}, use_tqdm=False)

            with out.open("a") as f:
                for site, output in zip(chunk.index, outputs, strict=True):
                    f.write(json.dumps({"site": site} | parse(output.outputs[0].text), ensure_ascii=False) + "\n")

            progress.update(len(chunk))


if __name__ == "__main__":
    main()
