import base64
import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Optional

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from core.config import config
from creova.music_engine import background_music_engine
from creova.voiceover import VoiceoverGenerationError, voiceover_engine

logger = logging.getLogger(__name__)

UPLOAD_DIR = config.DATA_DIR / "user_uploads"
BRAND_LOGO_PATH = config.DATA_DIR / "brand_logo.png"
FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"

THEMES = [
    {
        "id": "midnight_indigo",
        "bg": (15, 23, 42),
        "bg2": (49, 46, 129),
        "card": (22, 32, 56),
        "accent": (129, 140, 248),
        "text": (248, 250, 252),
        "muted": (203, 213, 225),
    },
    {
        "id": "editorial_cream",
        "bg": (245, 243, 239),
        "bg2": (224, 231, 255),
        "card": (255, 255, 255),
        "accent": (79, 70, 229),
        "text": (15, 23, 42),
        "muted": (71, 85, 105),
    },
    {
        "id": "emerald_studio",
        "bg": (6, 30, 27),
        "bg2": (17, 94, 89),
        "card": (12, 48, 43),
        "accent": (52, 211, 153),
        "text": (240, 253, 250),
        "muted": (167, 243, 208),
    },
    {
        "id": "sunset_slate",
        "bg": (28, 20, 48),
        "bg2": (109, 40, 217),
        "card": (42, 30, 70),
        "accent": (251, 146, 60),
        "text": (255, 251, 235),
        "muted": (226, 232, 240),
    },
]


def strip_markdown(text: str) -> str:
    """Remove raw markdown symbols (**, __, ###, `) so text renders cleanly on social platforms."""
    if not text:
        return ""
    cleaned = text.replace("**", "").replace("__", "").replace("`", "")
    cleaned = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", cleaned)
    return cleaned.strip()


def _load_font(bold: bool = False, size: int = 28):
    candidates = [
        str(FONTS_DIR / ("Arial-Bold.ttf" if bold else "Arial.ttf")),
        "C:\\Windows\\Fonts\\arialbd.ttf" if bold else "C:\\Windows\\Fonts\\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


class AIMediaGenerator:
    """Multi-provider AI image & video generator with automatic Brand Logo & Watermark compositing.

    Image Priority Chain:
      1. OpenAI Images (gpt-image-1 / dall-e-3)
      2. Google Gemini Image Generation (gemini-2.5-flash-image / gemini-nano-banana-2.1 / imagen-4.0)
      3. Pollinations FLUX.1 (vivid photorealistic/editorial scene prompts)
      4. Full-bleed Editorial Poster Card (guaranteed crisp fallback)
    """

    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or UPLOAD_DIR
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _build_art_prompt(title: str, caption: str, visual_suggestion: str, platform: str) -> str:
        clean_title = strip_markdown(title)
        clean_cap = strip_markdown(caption)[:320]
        concept = strip_markdown(visual_suggestion) or clean_title

        try:
            if config.OPENAI_API_KEY or config.GROQ_API_KEY or config.GEMINI_API_KEY:
                from lib.llm_client import llm_client

                sys_prompt = (
                    "You are a senior visual director creating scroll-stopping Instagram & LinkedIn photography and illustrations. "
                    "Turn the post topic into ONE vivid, concrete, photorealistic editorial scene (max 50 words). "
                    "Be concrete (real people, desk setups, warm studio lighting, clean architectural scenes, modern tech workspace) — "
                    "NEVER ask for vague abstract cubes or floating neon shapes. "
                    "Do NOT include text, letters, or logos inside the generated image."
                )
                user_msg = f"Platform: {platform}\nTitle: {clean_title}\nConcept: {concept}\nContext: {clean_cap}\nScene prompt:"
                art = llm_client.generate(user_msg, system_prompt=sys_prompt, temperature=0.65, max_tokens=150)
                art = strip_markdown(art).strip('"\' ')
                if len(art) > 15:
                    return (
                        f"{art}, crisp photorealistic editorial photography, 35mm lens, shallow depth of field, "
                        "rich natural lighting, ultra sharp focus, no text, no watermark"
                    )
        except Exception as e:
            logger.debug(f"LLM art prompt fallback: {e}")

        if platform == "instagram":
            return (
                f"Vibrant editorial lifestyle photography illustrating {concept}, a focused creator working in a warm sunlit modern studio "
                "with laptop and clean notebook, cinematic golden-hour lighting, 35mm lens, crisp sharp focus, no text, no letters"
            )
        return (
            f"Clean modern editorial photography illustrating {concept}, sleek architectural workspace with warm daylight, "
            "subtle indigo and slate tones, shot on 50mm lens, ultra sharp focus, no text, no letters"
        )

    @staticmethod
    def _fit_to_platform(img: Image.Image, width: int, height: int) -> Image.Image:
        rgb = img.convert("RGB")
        src_w, src_h = rgb.size
        target_ratio = width / height
        src_ratio = src_w / src_h

        if src_ratio > target_ratio:
            new_w = int(src_h * target_ratio)
            left = (src_w - new_w) // 2
            rgb = rgb.crop((left, 0, left + new_w, src_h))
        elif src_ratio < target_ratio:
            new_h = int(src_w / target_ratio)
            top = (src_h - new_h) // 2
            rgb = rgb.crop((0, top, src_w, top + new_h))

        return rgb.resize((width, height), Image.Resampling.LANCZOS)

    @staticmethod
    def _resolve_brand_label(brand_label: Optional[str] = None) -> str:
        if brand_label and brand_label.strip():
            return brand_label.strip()[:28]
        try:
            from core.database import db

            saved = db.get_bot_state("brand_watermark_label")
            if saved and saved.strip():
                return saved.strip()[:28]
        except Exception:
            pass
        env_label = os.getenv("CREOVA_WATERMARK_TEXT", "").strip()
        if env_label:
            return env_label[:28]
        return "CREOVA"

    @staticmethod
    def _build_watermark_overlay(
        w: int,
        h: int,
        *,
        brand_label: Optional[str] = None,
        logo_path: Optional[str] = None,
        subtle: bool = False,
    ) -> Image.Image:
        """Build a transparent RGBA overlay with optional bottom scrim, CREOVA AI badge, and custom brand pill."""
        label = AIMediaGenerator._resolve_brand_label(brand_label)
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))

        # Subtle bottom film scrim so lower-third captions & watermark stay legible without darkening the scene
        scrim_h = max(72, int(h * (0.10 if subtle else 0.14)))
        s_draw = ImageDraw.Draw(overlay)
        max_scrim_a = 75 if subtle else 115
        for y in range(scrim_h):
            alpha = int(max_scrim_a * (y / max(1, scrim_h - 1)) ** 1.6)
            s_draw.line([(0, h - scrim_h + y), (w, h - scrim_h + y)], fill=(8, 12, 22, alpha))

        scale = max(0.70, min(1.30, w / 1080.0)) * (0.82 if subtle else 1.0)
        margin = int((26 if subtle else 34) * (w / 1080.0))
        icon_size = int(34 * scale) if subtle else int(40 * scale)
        pad_x = int(12 * scale)
        pad_y = int(8 * scale)
        font_wm = _load_font(bold=True, size=max(14, int(19 * scale)))

        draw = ImageDraw.Draw(overlay)
        tbox = draw.textbbox((0, 0), label, font=font_wm)
        tw = tbox[2] - tbox[0]
        th = tbox[3] - tbox[1]

        pill_h = max(icon_size + pad_y, th + pad_y * 2)
        pill_w = pad_x + icon_size + int(8 * scale) + tw + pad_x + int(4 * scale)
        px1 = w - margin - pill_w
        py1 = h - margin - pill_h
        px2 = w - margin
        py2 = h - margin

        pill_fill_a = 135 if subtle else 198
        pill_border_a = 120 if subtle else 185
        draw.rounded_rectangle(
            [(px1, py1), (px2, py2)],
            radius=int(pill_h // 2),
            fill=(15, 23, 42, pill_fill_a),
            outline=(165, 180, 252, pill_border_a),
            width=1 if subtle else max(1, int(2 * scale)),
        )

        ix = px1 + pad_x
        iy = py1 + (pill_h - icon_size) // 2
        custom_logo = logo_path if (logo_path and os.path.exists(logo_path)) else (str(BRAND_LOGO_PATH) if BRAND_LOGO_PATH.exists() else "")

        logo_pasted = False
        if custom_logo:
            try:
                lg = Image.open(custom_logo).convert("RGBA").resize((icon_size, icon_size), Image.Resampling.LANCZOS)
                mask = Image.new("L", (icon_size, icon_size), 0)
                ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (icon_size, icon_size)], radius=int(icon_size * 0.28), fill=225 if subtle else 255)
                overlay.paste(lg, (ix, iy), mask)
                logo_pasted = True
            except Exception:
                logo_pasted = False

        if not logo_pasted:
            draw.rounded_rectangle(
                [(ix, iy), (ix + icon_size, iy + icon_size)],
                radius=int(icon_size * 0.28),
                fill=(79, 70, 229, 200 if subtle else 255),
            )
            bolt = [
                (ix + icon_size * 0.56, iy + icon_size * 0.16),
                (ix + icon_size * 0.26, iy + icon_size * 0.54),
                (ix + icon_size * 0.48, iy + icon_size * 0.54),
                (ix + icon_size * 0.42, iy + icon_size * 0.84),
                (ix + icon_size * 0.74, iy + icon_size * 0.44),
                (ix + icon_size * 0.52, iy + icon_size * 0.44),
            ]
            draw.polygon([(int(x), int(y)) for x, y in bolt], fill=(255, 255, 255, 225 if subtle else 255))

        tx = ix + icon_size + int(8 * scale)
        ty = py1 + (pill_h - th) // 2 - int(2 * scale)
        draw.text((tx, ty), label, fill=(248, 250, 252, 215 if subtle else 245), font=font_wm)

        if not subtle:
            font_micro = _load_font(bold=True, size=max(13, int(15 * scale)))
            draw.rounded_rectangle(
                [(margin, margin), (margin + int(106 * scale), margin + int(30 * scale))],
                radius=int(15 * scale),
                fill=(15, 23, 42, 145),
                outline=(255, 255, 255, 85),
                width=1,
            )
            draw.text(
                (margin + int(14 * scale), margin + int(6 * scale)),
                "CREOVA AI",
                fill=(241, 245, 249, 225),
                font=font_micro,
            )
        return overlay

    @staticmethod
    def _apply_brand_watermark(
        img: Image.Image,
        *,
        brand_label: Optional[str] = None,
        logo_path: Optional[str] = None,
    ) -> Image.Image:
        """Composite a crisp Brand Logo emblem + frosted watermark pill onto the visual."""
        base = img.convert("RGBA")
        overlay = AIMediaGenerator._build_watermark_overlay(
            base.size[0],
            base.size[1],
            brand_label=brand_label,
            logo_path=logo_path,
        )
        return Image.alpha_composite(base, overlay).convert("RGB")

    def _try_openai_image(self, prompt: str, width: int, height: int) -> Optional[Image.Image]:
        api_key = config.OPENAI_API_KEY
        if not api_key or api_key.startswith("sk-or-"):
            return None
        size = "1024x1024" if width == height else "1792x1024"
        for model_name in ("gpt-image-1", "dall-e-3"):
            try:
                payload: dict[str, Any] = {"model": model_name, "prompt": prompt[:950], "n": 1}
                if model_name == "dall-e-3":
                    payload["size"] = size
                else:
                    payload["size"] = "1024x1024" if width == height else "1536x1024"
                resp = requests.post(
                    "https://api.openai.com/v1/images/generations",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=30,
                )
                if resp.status_code == 200:
                    data = resp.json().get("data", [])
                    if data:
                        if data[0].get("b64_json"):
                            raw = base64.b64decode(data[0]["b64_json"])
                            return self._fit_to_platform(Image.open(io.BytesIO(raw)), width, height)
                        if data[0].get("url"):
                            img_resp = requests.get(data[0]["url"], timeout=20)
                            if img_resp.status_code == 200:
                                return self._fit_to_platform(Image.open(io.BytesIO(img_resp.content)), width, height)
                else:
                    logger.warning(f"OpenAI {model_name} image HTTP {resp.status_code}: {resp.text[:180]}")
                    if resp.status_code in (401, 402, 403, 429):
                        return None
            except Exception as e:
                logger.warning(f"OpenAI {model_name} image failed: {e}")
        return None

    def _try_gemini_image(self, prompt: str, width: int, height: int) -> Optional[Image.Image]:
        api_key = config.GEMINI_API_KEY
        if not api_key:
            return None

        # 1. Gemini 2.5 Flash Image via generateContent (responseModalities: ["TEXT", "IMAGE"])
        for model in ("gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"):
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": [{"parts": [{"text": prompt[:950]}]}],
                        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                    },
                    timeout=30,
                )
                if resp.status_code == 200:
                    for cand in resp.json().get("candidates", []):
                        for part in cand.get("content", {}).get("parts", []):
                            inline = part.get("inlineData") or part.get("inline_data")
                            if inline and inline.get("data"):
                                raw = base64.b64decode(inline["data"])
                                return self._fit_to_platform(Image.open(io.BytesIO(raw)), width, height)
                else:
                    logger.debug(f"Gemini {model} HTTP {resp.status_code}: {resp.text[:180]}")
                    if resp.status_code in (401, 402, 403, 429):
                        return None
            except Exception as e:
                logger.debug(f"Gemini {model} failed: {e}")

        # 2. Gemini Interactions API (gemini-nano-banana-2.1)
        try:
            resp = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                    "Api-Revision": "2026-05-20",
                },
                json={
                    "model": "gemini-nano-banana-2.1",
                    "input": [{"type": "text", "text": prompt[:950]}],
                },
                timeout=45,
            )
            if resp.status_code == 200:
                body = resp.json()
                out_img = body.get("output_image") or {}
                if out_img.get("data"):
                    raw = base64.b64decode(out_img["data"])
                    return self._fit_to_platform(Image.open(io.BytesIO(raw)), width, height)
                for step in body.get("outputs", []):
                    if isinstance(step, dict) and step.get("type") == "image" and step.get("data"):
                        raw = base64.b64decode(step["data"])
                        return self._fit_to_platform(Image.open(io.BytesIO(raw)), width, height)
        except Exception as e:
            logger.debug(f"Gemini interactions image failed: {e}")

        # 3. Imagen 4 / 3 predict endpoint fallback
        aspect = "1:1" if width == height else "16:9"
        for model in ("imagen-4.0-generate-001", "imagen-3.0-generate-002"):
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:predict?key={api_key}",
                    headers={"Content-Type": "application/json"},
                    json={
                        "instances": [{"prompt": prompt[:950]}],
                        "parameters": {"sampleCount": 1, "aspectRatio": aspect},
                    },
                    timeout=45,
                )
                if resp.status_code == 200:
                    preds = resp.json().get("predictions", [])
                    if preds and preds[0].get("bytesBase64Encoded"):
                        raw = base64.b64decode(preds[0]["bytesBase64Encoded"])
                        return self._fit_to_platform(Image.open(io.BytesIO(raw)), width, height)
            except Exception as e:
                logger.debug(f"Gemini {model} failed: {e}")

        return None

    def _try_remote_flux(self, prompt: str, width: int, height: int) -> Optional[Image.Image]:
        self._last_flux_rate_limited = False
        clean_p = re.sub(r"\s+", " ", prompt).strip()[:220]
        encoded = urllib.parse.quote(clean_p)
        seed = abs(hash(clean_p)) % 100000
        req_w, req_h = (768, 1360) if height > width else ((1024, 576) if width > height else (1024, 1024))
        pollinations_key = os.getenv("POLLINATIONS_API_KEY", "").strip()
        url = f"https://image.pollinations.ai/prompt/{encoded}?model=flux&width={req_w}&height={req_h}&nologo=true&seed={seed}"
        if pollinations_key:
            url += f"&key={urllib.parse.quote(pollinations_key)}"
        headers = {"User-Agent": "CREOVA/2.0"}
        if pollinations_key:
            headers["Authorization"] = f"Bearer {pollinations_key}"
        for attempt in range(1):
            try:
                resp = requests.get(url, headers=headers, timeout=16)
                if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                    img = Image.open(io.BytesIO(resp.content)).convert("RGB")
                    w, h = img.size
                    if h > 64:
                        img = img.crop((0, 0, w, h - 32))
                    return self._fit_to_platform(img, width, height)
                if resp.status_code in (402, 429):
                    self._last_flux_rate_limited = True
                    logger.info(f"Remote FLUX HTTP {resp.status_code} rate limit; skipping remaining FLUX scene calls.")
                    return None
            except Exception as e:
                logger.warning(f"Remote FLUX image generation failed ({e}); switching to fallback visual.")
        return None

    def _try_huggingface_image(self, prompt: str, width: int, height: int) -> Optional[Image.Image]:
        hf_key = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY") or "").strip()
        if not hf_key:
            return None
        try:
            resp = requests.post(
                "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                headers={"Authorization": f"Bearer {hf_key}", "Content-Type": "application/json"},
                json={"inputs": prompt[:500]},
                timeout=45,
            )
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                return self._fit_to_platform(Image.open(io.BytesIO(resp.content)).convert("RGB"), width, height)
        except Exception as e:
            logger.debug(f"HuggingFace FLUX failed: {e}")
        return None

    @staticmethod
    def _extract_photo_query(visual_description: str, scene_role: str = "", scene_idx: int = 0) -> str:
        """Extract genuine topic-specific visual nouns/adjectives from visual_description so different topics produce different imagery."""
        clean = strip_markdown(visual_description or "").lower()
        noise = (
            r"\b(cinematic|close-up|medium|wide|establishing|over-the-shoulder|shot|shallow|depth|of|field|"
            r"warm|cool|key|rim|light|lighting|lights|shadows|35mm|cinema|lens|photorealistic|editorial|"
            r"scene|ultra|crisp|photography|photograph|no|text|captions|watermark|natural|window|sunlight|"
            r"inviting|modern|clean|bokeh|lifestyle|film|grain|sleek|ambient|indigo|edge|glow|architectural|"
            r"framing|uncluttered|minimal|minimalist|contrast|vivid|dramatic|soft|subtly|illustrating|showing|"
            r"macro|smooth|portrait|aspect|ratio|stage|focused|atmosphere|golden|hour|bright|dark|moody)\b"
        )
        stripped = re.sub(noise, " ", clean)
        stop = {"with", "from", "into", "over", "across", "near", "while", "during", "through", "about", "that", "this", "what", "when", "where", "your", "their", "beside", "toward", "looking"}
        tokens = [w for w in re.findall(r"[a-z]{3,}", stripped) if w not in stop]
        seen: list[str] = []
        for tok in tokens:
            if tok not in seen:
                seen.append(tok)
            if len(seen) >= 4:
                break
        if len(seen) >= 2:
            return " ".join(seen)
        if len(seen) == 1:
            return f"{seen[0]} scene"
        return " ".join(re.findall(r"[a-z]{3,}", clean)[:3]) or "creative studio"

    def _try_pexels_photo(
        self,
        visual_description: str,
        width: int,
        height: int,
        scene_role: str = "",
        scene_idx: int = 0,
        used_urls: Optional[set[str]] = None,
    ) -> Optional[Image.Image]:
        pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
        if not pexels_key:
            return None
        orient = "portrait" if height > width else ("landscape" if width > height else "square")
        query = self._extract_photo_query(visual_description, scene_role=scene_role, scene_idx=scene_idx)
        try:
            resp = requests.get(
                "https://api.pexels.com/v1/search",
                headers={"Authorization": pexels_key},
                params={"query": query, "orientation": orient, "per_page": 8},
                timeout=15,
            )
            if resp.status_code == 200:
                for p in resp.json().get("photos") or []:
                    src_map = p.get("src") or {}
                    img_url = src_map.get("large2x") or src_map.get("large") or src_map.get("original")
                    if not img_url or (used_urls is not None and img_url in used_urls):
                        continue
                    dl = requests.get(img_url, timeout=18)
                    if dl.status_code == 200 and len(dl.content) > 12000:
                        if used_urls is not None:
                            used_urls.add(img_url)
                        return self._fit_to_platform(Image.open(io.BytesIO(dl.content)).convert("RGB"), width, height)
        except Exception as e:
            logger.debug(f"Pexels photo lookup failed: {e}")
        return None

    def _try_openverse_editorial_photo(
        self,
        visual_description: str,
        width: int,
        height: int,
        scene_role: str = "",
        scene_idx: int = 0,
        used_urls: Optional[set[str]] = None,
    ) -> Optional[Image.Image]:
        """Fetch an unused CC0/Public-Domain photograph matching scene keywords when AI image endpoints throttle."""
        primary_q = self._extract_photo_query(visual_description, scene_role=scene_role, scene_idx=scene_idx)
        words_q = primary_q.split()
        fallback_queries = [primary_q]
        if len(words_q) > 2:
            fallback_queries.append(" ".join(words_q[:2]))
        elif len(words_q) >= 1 and "scene" not in words_q:
            fallback_queries.append(f"{words_q[0]} photography")
        bad_terms = (
            "museum", "archive", "engraving", "patent", "coin", "stamp", "manuscript", "map",
            "chart", "scan", "screenshot", "flickr", "graffiti", "cartoon", "meme", "logo",
            "collage", "comic", "poster", "train", "subway",
        )
        for q in fallback_queries:
            try:
                page_num = 1 + (abs(hash(f"{primary_q}:{scene_idx}")) % 2)
                resp = requests.get(
                    "https://api.openverse.org/v1/images/",
                    headers={"User-Agent": "CREOVA/2.0 (Educational Social Media Studio)"},
                    params={
                        "q": q,
                        "license": "cc0,pdm",
                        "category": "photograph",
                        "extension": "jpg",
                        "mature": "false",
                        "page": page_num,
                        "page_size": 15,
                    },
                    timeout=10,
                )
                if resp.status_code != 200:
                    continue
                tried_dl = 0
                for res in resp.json().get("results") or []:
                    img_url = str(res.get("url") or "").strip()
                    if not img_url or (used_urls is not None and img_url in used_urls):
                        continue
                    title_low = str(res.get("title") or "").lower()
                    tag_names = " ".join(str(t.get("name") or "") for t in (res.get("tags") or [])).lower()
                    if any(b in title_low or b in tag_names for b in bad_terms):
                        continue
                    rw = int(res.get("width") or 0)
                    rh = int(res.get("height") or 0)
                    if rw < 640 or rh < 480:
                        continue
                    # Avoid awkward extreme crops against aspect ratio
                    if height > width and rw > rh * 1.9:
                        continue
                    if width > height and rh > rw * 1.6:
                        continue
                    tried_dl += 1
                    if tried_dl > 3:
                        break
                    dl = requests.get(img_url, headers={"User-Agent": "CREOVA/2.0"}, timeout=6)
                    if dl.status_code == 200 and dl.headers.get("content-type", "").startswith("image/") and len(dl.content) > 12000:
                        try:
                            im = Image.open(io.BytesIO(dl.content)).convert("RGB")
                            if used_urls is not None:
                                used_urls.add(img_url)
                            return self._fit_to_platform(im, width, height)
                        except Exception:
                            continue
            except Exception as e:
                logger.debug(f"Openverse lookup failed for '{q}': {e}")
        return None

    def _render_editorial_fallback(
        self,
        *,
        title: str,
        caption: str,
        platform: str,
        pillar: str = "",
        theme_idx: int = 0,
        width: int = 1080,
        height: int = 1080,
    ) -> Image.Image:
        """Full-bleed modern poster visual fallback with structured insight card (no empty whitespace)."""
        theme = THEMES[theme_idx % len(THEMES)]
        img = Image.new("RGB", (width, height), theme["bg"])
        draw = ImageDraw.Draw(img)

        # Rich diagonal/vertical gradient background
        for y in range(height):
            ratio = y / max(1, height - 1)
            r = int(theme["bg"][0] * (1 - ratio) + theme["bg2"][0] * ratio)
            g = int(theme["bg"][1] * (1 - ratio) + theme["bg2"][1] * ratio)
            b = int(theme["bg"][2] * (1 - ratio) + theme["bg2"][2] * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Subtle architectural grid
        grid_col = tuple(min(255, c + 14) if sum(theme["bg"]) < 380 else max(0, c - 14) for c in theme["bg"])
        for x in range(80, width, 80):
            draw.line([(x, 0), (x, height)], fill=grid_col, width=1)
        for y in range(80, height, 80):
            draw.line([(0, y), (width, y)], fill=grid_col, width=1)

        pad = 72
        card_top = 110 if width == height else 72
        card_bot = height - 110 if width == height else height - 86
        draw.rounded_rectangle(
            [(pad, card_top), (width - pad, card_bot)],
            radius=30,
            fill=theme["card"],
            outline=theme["accent"],
            width=3,
        )

        inner_x = pad + 52
        inner_y = card_top + 48
        font_kicker = _load_font(bold=True, size=22)
        font_title = _load_font(bold=True, size=48 if width == height else 38)
        font_body = _load_font(bold=False, size=27 if width == height else 23)

        clean_title = strip_markdown(title or "Key Insight")
        kicker = strip_markdown(pillar or ("DAILY BREAKDOWN" if platform == "instagram" else "KEY TAKEAWAY")).upper()
        kbox = draw.textbbox((0, 0), kicker[:34], font=font_kicker)
        draw.rounded_rectangle(
            [(inner_x, inner_y), (inner_x + (kbox[2] - kbox[0]) + 32, inner_y + 42)],
            radius=12,
            fill=theme["accent"],
        )
        draw.text((inner_x + 16, inner_y + 9), kicker[:34], fill=(255, 255, 255), font=font_kicker)

        ty = inner_y + 68
        for line in textwrap.wrap(clean_title, width=25 if width == height else 38)[:3]:
            draw.text((inner_x, ty), line, fill=theme["text"], font=font_title)
            ty += 58 if width == height else 46

        ty += 16
        draw.line([(inner_x, ty), (width - pad - 52, ty)], fill=theme["accent"], width=3)
        ty += 28

        # Extract clean takeaways without trailing colons or duplicate title
        body_clean = strip_markdown(re.sub(r"#\w+", "", caption or ""))
        lines = [
            ln.strip()
            for ln in body_clean.splitlines()
            if ln.strip()
            and ln.strip().lower() != clean_title.lower()
            and not ln.strip().endswith(":")
        ]
        bullet_lines = [ln for ln in lines if ln.startswith(("•", "-", "1.", "2.", "3."))][:3]
        display_lines = bullet_lines or lines[:3]

        for blk in display_lines:
            wrapped = textwrap.wrap(blk, width=36 if width == height else 56)[:3]
            for wline in wrapped:
                if ty > card_bot - 56:
                    break
                draw.text((inner_x, ty), wline, fill=theme["muted"], font=font_body)
                ty += 46 if width == height else 36
            ty += 18 if width == height else 12

        return img

    def generate_for_post(
        self,
        *,
        title: str,
        caption: str,
        platform: str = "instagram",
        pillar: str = "",
        visual_suggestion: str = "",
        hashtags: Optional[list[str]] = None,
        use_remote: Optional[bool] = None,
        theme_idx: Optional[int] = None,
        brand_label: Optional[str] = None,
        logo_path: Optional[str] = None,
        apply_watermark: bool = True,
    ) -> dict[str, Any]:
        """Generate a JPEG visual sized for the target platform with Brand Logo & Watermark."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        is_square = platform == "instagram"
        width, height = (1080, 1080) if is_square else (1200, 675)

        if use_remote is None:
            use_remote = os.getenv("CREOVA_DISABLE_REMOTE_MEDIA", "") != "1"

        img: Optional[Image.Image] = None
        source = "creova_editorial_card"

        if use_remote:
            art_prompt = self._build_art_prompt(title, caption, visual_suggestion, platform)
            img = self._try_openai_image(art_prompt, width, height)
            if img is not None:
                source = "openai_image"
            if img is None:
                img = self._try_gemini_image(art_prompt, width, height)
                if img is not None:
                    source = "gemini_image"
            if img is None:
                img = self._try_remote_flux(art_prompt, width, height)
                if img is not None:
                    source = "pollinations_flux"

        if img is None:
            idx = theme_idx if theme_idx is not None else abs(hash(f"{title}:{platform}")) % len(THEMES)
            img = self._render_editorial_fallback(
                title=title,
                caption=caption,
                platform=platform,
                pillar=pillar,
                theme_idx=idx,
                width=width,
                height=height,
            )

        if apply_watermark:
            img = self._apply_brand_watermark(img, brand_label=brand_label, logo_path=logo_path)

        filename = f"ai_{platform}_{uuid.uuid4().hex[:10]}.jpg"
        dest = self.output_dir / filename
        img.save(dest, "JPEG", quality=93)

        return {
            "filename": filename,
            "media_path": str(dest),
            "media_url": f"/uploads/{filename}",
            "media_type": "image",
            "mime_type": "image/jpeg",
            "width": width,
            "height": height,
            "size_bytes": dest.stat().st_size,
            "generator_source": source,
        }

    @staticmethod
    def _find_ffmpeg() -> Optional[str]:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        try:
            import imageio_ffmpeg

            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).exists():
                return exe
        except Exception:
            pass

        # Fallback for Windows WinGet / manual installs when an older shell PATH lacks ffmpeg
        candidates = [
            Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe",
            Path("C:/ffmpeg/bin/ffmpeg.exe"),
            Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)

        winget_packages = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
        if winget_packages.exists():
            for match in winget_packages.rglob("ffmpeg.exe"):
                if match.is_file():
                    return str(match)
        return None

    @staticmethod
    def _find_ffprobe(ffmpeg_exe: Optional[str] = None) -> Optional[str]:
        exe = shutil.which("ffprobe")
        if exe:
            return exe
        if ffmpeg_exe:
            ffp = Path(ffmpeg_exe)
            for name in ("ffprobe.exe", "ffprobe.EXE", "ffprobe"):
                cand = ffp.with_name(name)
                if cand.exists():
                    return str(cand)
        return None

    @classmethod
    def probe_video(cls, video_path: str, ffmpeg_exe: Optional[str] = None) -> dict[str, Any]:
        """Inspect a generated MP4 via ffprobe to verify duration, codec, dimensions, and audio tracks."""
        ff_exe = ffmpeg_exe or cls._find_ffmpeg()
        ffprobe_exe = cls._find_ffprobe(ff_exe)
        if ffprobe_exe:
            proc = subprocess.run(
                [
                    ffprobe_exe,
                    "-v", "error",
                    "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate",
                    "-of", "json",
                    str(video_path),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                streams = data.get("streams") or []
                v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
                a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                dur = float((data.get("format") or {}).get("duration") or 0.0)
                w = int(v_stream.get("width") or 0)
                h = int(v_stream.get("height") or 0)
                rate_raw = str(v_stream.get("r_frame_rate") or "24/1")
                if "/" in rate_raw:
                    num, den = rate_raw.split("/", 1)
                    fps = round(float(num) / max(1.0, float(den)), 2)
                else:
                    fps = float(rate_raw or 24.0)
                return {
                    "codec": str(v_stream.get("codec_name") or ""),
                    "width": w,
                    "height": h,
                    "aspect_ratio": "9:16" if h > w else ("16:9" if w > h else "1:1"),
                    "duration": round(dur, 3),
                    "fps": fps,
                    "has_audio": a_stream is not None,
                    "audio_codec": str(a_stream.get("codec_name") or "") if a_stream else None,
                }
        raise RuntimeError("ffprobe executable not found to validate generated MP4 duration and streams.")

    @staticmethod
    def _resolve_video_plan_params(
        platform: str,
        duration_seconds: Optional[float] = None,
        scene_count: Optional[int] = None,
    ) -> tuple[float, int]:
        """Resolve platform-specific defaults for duration and scene count."""
        is_ig = platform == "instagram"
        target_dur = float(duration_seconds) if duration_seconds is not None else (35.0 if is_ig else 50.0)
        if target_dur < 5.0 or target_dur > 180.0:
            raise ValueError("duration_seconds must be between 5 and 180 seconds.")

        if scene_count is not None:
            n_scenes = int(scene_count)
            if n_scenes < 2 or n_scenes > 15:
                raise ValueError("scene_count must be between 2 and 15.")
        else:
            if is_ig:
                n_scenes = max(5, min(8, int(round(target_dur / 6.0))))
            else:
                n_scenes = max(6, min(10, int(round(target_dur / 6.5))))

        if target_dur < n_scenes * 1.2:
            raise ValueError(f"duration_seconds ({target_dur}s) is too short for {n_scenes} scenes.")
        return round(target_dur, 2), n_scenes

    @staticmethod
    def _allocate_scene_durations(
        total_duration: float,
        scene_count: int,
        platform: str,
        transition_dur: float = 0.4,
    ) -> tuple[list[float], list[float]]:
        """Allocate per-scene input clip durations (accounting for xfade overlap) and display durations."""
        n = scene_count
        total_overlap = (n - 1) * transition_dur
        clip_budget = round(total_duration + total_overlap, 3)

        # First scene delivers an immediate hook in the first ~3s for Instagram Reels
        if platform == "instagram" and total_duration >= 15.0 and n >= 3:
            first_clip = min(3.8, max(3.0, 3.0 + transition_dur))
        else:
            first_clip = min(5.5, max(3.0, clip_budget / n * 0.85))

        remaining_budget = max(1.2 * (n - 1), clip_budget - first_clip)
        weights = []
        for idx in range(1, n):
            if idx == n - 1:
                weights.append(0.95)  # Conclusion & CTA
            elif idx <= (n // 2):
                weights.append(1.15)  # Educational / framework / example core
            else:
                weights.append(1.0)

        w_sum = sum(weights) or 1.0
        clip_durs = [round(first_clip, 3)]
        for w in weights:
            clip_durs.append(round(remaining_budget * (w / w_sum), 3))

        # Reconcile any floating-point rounding difference onto the middle educational scene
        diff = round(clip_budget - sum(clip_durs), 3)
        adjust_idx = min(n - 1, 1)
        clip_durs[adjust_idx] = round(clip_durs[adjust_idx] + diff, 3)

        # Readable non-overlapping display durations summing cleanly to total_duration
        display_durs = [round(clip_durs[0] - transition_dur * 0.5, 2)]
        for i in range(1, n - 1):
            display_durs.append(round(clip_durs[i] - transition_dur, 2))
        display_durs.append(round(total_duration - sum(display_durs), 2))
        return clip_durs, display_durs

    @staticmethod
    def _fit_narration_to_duration(text: str, duration_seconds: float) -> str:
        """Fit voiceover narration word count smoothly to scene duration without clipping complete sentences mid-phrase."""
        clean = " ".join(strip_markdown(text or "").split())
        if not clean:
            return ""
        # Allow slightly wider ceiling (~2.9 words/sec + 2-word cushion) since VoiceoverEngine smoothly applies subtle atempo
        max_words = max(6, int(round(duration_seconds * 2.9)) + 2)
        words = clean.split()
        if len(words) <= max_words:
            return clean
        candidate = " ".join(words[:max_words])
        last_punct = max(candidate.rfind("."), candidate.rfind("!"), candidate.rfind("?"))
        if last_punct >= int(len(candidate) * 0.45):
            return candidate[: last_punct + 1]
        trimmed = candidate.rstrip(",;:-—")
        dangling = {"to", "for", "of", "in", "on", "at", "by", "with", "from", "and", "or", "but", "the", "a", "an", "before", "after", "while", "into"}
        t_words = trimmed.split()
        while len(t_words) > 4 and t_words[-1].lower().strip(",.;:") in dangling:
            t_words.pop()
        trimmed = " ".join(t_words).rstrip(",;:-—")
        if trimmed[-1:] not in ".!?":
            trimmed += "."
        return trimmed

    @classmethod
    def _build_video_storyboard(
        cls,
        *,
        title: str,
        caption: str,
        reel_script: str,
        platform: str,
        pillar: str,
        visual_suggestion: str,
        display_durs: list[float],
        language: str = "en",
        visual_style: str = "cinematic",
        use_remote: bool = True,
    ) -> dict[str, Any]:
        """Generate a complete, visual-first cinematic storyboard with per-scene camera movement,
        animation instructions, narration tailored to scene duration, optional sparse text overlays, and transitions."""
        n = len(display_durs)
        is_ig = platform == "instagram"
        clean_title = strip_markdown(title or "Key Insight")
        clean_cap = strip_markdown(re.sub(r"#\w+", "", caption or ""))
        clean_pillar = strip_markdown(pillar or ("AI Creator Workflow" if is_ig else "Engineering & Strategy"))

        transitions_pool = ["dissolve", "smoothleft", "fadeblack", "circleopen", "smoothup", "wipeleft"]
        camera_pool = ["dolly_push", "pan_right", "zoom_out", "tilt_up", "pan_left", "zoom_in"]
        style_cues = {
            "cinematic": "shallow depth of field, warm key light, subtle cool rim shadows, 35mm cinema lens, photorealistic editorial scene",
            "warm_studio": "warm natural window sunlight, inviting modern creator desk, crisp lens bokeh, lifestyle film grain",
            "tech_future": "sleek modern glass studio, subtle ambient indigo edge glow, crisp ultra-modern workspace photography",
            "editorial_clean": "clean natural daylight architectural framing, uncluttered minimal studio aesthetic, crisp contrast",
        }
        style_desc = style_cues.get(visual_style, style_cues["cinematic"])

        if is_ig:
            role_templates = [
                ("HOOK", "dissolve", "dolly_push"),
                ("THE STRUGGLE", "smoothleft", "pan_right"),
                ("DISCOVERY", "circleopen", "zoom_out"),
                ("DEMONSTRATION", "smoothup", "tilt_up"),
                ("TRANSFORMATION", "dissolve", "pan_left"),
                ("PITFALL FIX", "wipeleft", "zoom_in"),
                ("MOMENTUM", "smoothleft", "pan_right"),
                ("CONCLUSION & CTA", "fadeblack", "zoom_out"),
            ]
        else:
            role_templates = [
                ("OPENING THESIS", "dissolve", "dolly_push"),
                ("THE BOTTLENECK", "smoothleft", "pan_right"),
                ("NEW PARADIGM", "fadeblack", "zoom_out"),
                ("FRAMEWORK STEP 1", "smoothup", "tilt_up"),
                ("FRAMEWORK STEP 2", "dissolve", "pan_left"),
                ("REAL APPLICATION", "circleopen", "zoom_in"),
                ("KEY NUANCE", "wipeleft", "pan_right"),
                ("SYSTEM OUTCOME", "smoothleft", "tilt_down"),
                ("STRATEGIC RECAP", "dissolve", "zoom_out"),
                ("EXECUTIVE CTA", "fadeblack", "dolly_push"),
            ]

        if n <= len(role_templates):
            selected_roles = [role_templates[0]] + role_templates[1 : n - 1] + [role_templates[-1]]
        else:
            selected_roles = list(role_templates)
            extra = n - len(role_templates)
            for e_idx in range(extra):
                selected_roles.insert(
                    -1,
                    (f"STORY BEAT {e_idx + 1}", transitions_pool[e_idx % len(transitions_pool)], camera_pool[e_idx % len(camera_pool)]),
                )

        lang_label = {"en": "English", "te": "Telugu", "hi": "Hindi", "ta": "Tamil"}.get(language, "English")

        # 1. Try LLM-generated visual-first cinematic storyboard when API keys & remote mode are active
        if use_remote and (config.OPENAI_API_KEY or config.GROQ_API_KEY or config.GEMINI_API_KEY):
            try:
                from lib.llm_client import llm_client

                durations_str = ", ".join(
                    f"Scene {i+1}: {d:.1f}s ({selected_roles[i][0]})" for i, d in enumerate(display_durs)
                )
                prompt = (
                    f"You are a film director creating a bespoke visual-first {platform.upper()} video strictly tailored to this topic.\n"
                    f"Topic: {clean_title}\nNiche/Pillar: {clean_pillar}\nVisual Concept: {visual_suggestion or clean_title}\n"
                    f"Context: {clean_cap[:550]}\nVisual Style: {style_desc}\n"
                    f"Total duration: {sum(display_durs):.1f}s across {n} scenes ({durations_str}).\n\n"
                    "Return ONLY valid minified JSON with key 'scenes' containing EXACTLY "
                    f"{n} concise objects (no extra prose, no markdown fences):\n"
                    '{"scenes":[{"scene_number":1,"narration":"Spoken line in ' + lang_label + ' (~10-16 words)","visual_description":"10-15 words describing exact topic-relevant real-world imagery, people, objects, lighting","camera_movement":"dolly_push","animation_instructions":"Motion cue","text_overlay":"2-4 words or empty","transition":"dissolve"}]}\n'
                    "Rules: EVERY scene's narration AND visual_description MUST directly depict this specific Topic (never generic filler). "
                    "Allowed camera_movement: dolly_push, pan_right, pan_left, zoom_in, zoom_out, tilt_up, tilt_down. "
                    "Allowed transition: dissolve, smoothleft, fadeblack, circleopen, smoothup, wipeleft. "
                    "Scene 1 hooks within 3s; middle scenes keep text_overlay empty string so visuals breathe; final scene closes with a topic-specific CTA."
                )
                raw = llm_client.generate(prompt, temperature=0.55, max_tokens=2600)
                cleaned_raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.IGNORECASE)
                raw_scenes: list[dict[str, Any]] = []
                match = re.search(r"\{.*\}", cleaned_raw, re.DOTALL)
                if match:
                    json_str = re.sub(r",\s*([}\]])", r"\1", match.group(0))
                    try:
                        parsed = json.loads(json_str)
                        if isinstance(parsed.get("scenes"), list):
                            raw_scenes = parsed["scenes"]
                    except Exception:
                        raw_scenes = []
                if len(raw_scenes) < n and '"scene_number"' in cleaned_raw:
                    # Salvage complete JSON scene objects even if trailing output was truncated
                    decoder = json.JSONDecoder()
                    pos = 0
                    salvaged: list[dict[str, Any]] = []
                    while pos < len(cleaned_raw):
                        idx_b = cleaned_raw.find("{", pos)
                        if idx_b < 0:
                            break
                        try:
                            obj, end_idx = decoder.raw_decode(cleaned_raw, idx_b)
                            if isinstance(obj, dict) and ("narration" in obj or "visual_description" in obj):
                                salvaged.append(obj)
                            pos = end_idx
                        except Exception:
                            pos = idx_b + 1
                    if len(salvaged) > len(raw_scenes):
                        raw_scenes = salvaged

                if isinstance(raw_scenes, list) and len(raw_scenes) >= max(2, n - 1):
                    scenes_out: list[dict[str, Any]] = []
                    for idx in range(min(n, len(raw_scenes))):
                        rs = raw_scenes[idx] or {}
                        role_name, def_trans, def_cam = selected_roles[idx]
                        tr = str(rs.get("transition") or def_trans).lower().strip()
                        if tr not in transitions_pool:
                            tr = def_trans
                        cam = str(rs.get("camera_movement") or def_cam).lower().strip()
                        if cam not in ("dolly_push", "pan_right", "pan_left", "zoom_in", "zoom_out", "tilt_up", "tilt_down"):
                            cam = def_cam
                        dur = display_durs[idx]
                        overlay_txt = strip_markdown(str(rs.get("text_overlay") or ""))[:42]
                        narr = cls._fit_narration_to_duration(str(rs.get("narration") or ""), dur)
                        vis = strip_markdown(str(rs.get("visual_description") or ""))[:220]
                        if not (narr and vis):
                            continue
                        scenes_out.append({
                            "scene_number": len(scenes_out) + 1,
                            "role": role_name,
                            "duration_seconds": dur,
                            "narration": narr,
                            "visual_description": vis,
                            "camera_movement": cam,
                            "animation_instructions": strip_markdown(str(rs.get("animation_instructions") or "Drifting warm dust bokeh with smooth foreground depth"))[:120],
                            "text_overlay": overlay_txt,
                            "heading": overlay_txt or clean_title[:50],
                            "supporting_text": narr[:110],
                            "transition": tr,
                        })
                    if len(scenes_out) == n - 1:
                        # Append topic-anchored closing CTA if only the final scene clipped
                        role_name, def_trans, def_cam = selected_roles[-1]
                        dur = display_durs[-1]
                        cta_n = cls._fit_narration_to_duration(f"Try this on {clean_title[:42]} today and follow for more insights.", dur)
                        scenes_out.append({
                            "scene_number": n,
                            "role": role_name,
                            "duration_seconds": dur,
                            "narration": cta_n,
                            "visual_description": f"{clean_title[:90]} triumphant closing scene, golden light, {style_desc}"[:220],
                            "camera_movement": def_cam,
                            "animation_instructions": "Smooth pull-out lens glow",
                            "text_overlay": "Save & Follow",
                            "heading": "Save & Follow",
                            "supporting_text": cta_n[:110],
                            "transition": def_trans,
                        })
                    if len(scenes_out) == n:
                        return {"scenes": scenes_out, "script_source": "llm_cinematic_storyboard"}
            except Exception as e:
                logger.warning(f"LLM cinematic storyboard unavailable, using rich narrative fallback: {e}")

        # 2. Topic-anchored visual-first storytelling fallback (leads visuals with actual topic & insights)
        raw_lines = [
            strip_markdown(ln).lstrip("•-0123456789.) ").strip()
            for ln in re.split(r"[\n]+|(?<=[.!?])\s+", f"{clean_cap}\n{reel_script}")
            if strip_markdown(ln).strip()
        ]
        insights: list[str] = []
        seen_norm: set[str] = set()
        for ln in raw_lines:
            norm = ln.lower()
            if len(ln) < 12 or norm in seen_norm or ln.endswith(":") or norm == clean_title.lower():
                continue
            seen_norm.add(norm)
            insights.append(ln)

        short_topic = clean_title[:56]
        vis_seed = strip_markdown(visual_suggestion) or short_topic

        def _ins(pos: int, fallback: str) -> str:
            return insights[pos] if pos < len(insights) else fallback

        def _vis(angle: str, pos: int = -1) -> str:
            snippet = insights[pos][:55] if (0 <= pos < len(insights)) else ""
            core = f"{vis_seed} — {snippet}, {angle}" if snippet else f"{vis_seed} — {angle}"
            return f"{core}, {style_desc}"

        narrative_bank: dict[str, tuple[str, str, str, str]] = {
            "HOOK": (
                f"Here is why {short_topic} changes everything once you see how it works.",
                _vis("dramatic opening close-up"),
                "Slow dolly push toward the focal subject with warm light particles",
                " ".join(short_topic.split()[:5]),
            ),
            "OPENING THESIS": (
                f"Let's unpack {short_topic} and why practical structure beats guesswork every single time.",
                _vis("wide establishing cinematic environment"),
                "Measured cinematic dolly push revealing foreground depth",
                " ".join(short_topic.split()[:5]),
            ),
            "THE STRUGGLE": (
                _ins(0, f"At first, getting {short_topic} right feels overwhelming without a clear framework."),
                _vis("challenging real-world problem moment, moody shadows", 0),
                "Gentle horizontal pan into soft evening shadow contrast",
                "",
            ),
            "THE BOTTLENECK": (
                _ins(0, f"Most bottlenecks in {short_topic} happen when teams rely on ad-hoc guesses instead of systems."),
                _vis("high-stakes bottleneck scene, focused atmosphere", 0),
                "Slow tracking pan with soft depth bokeh drift",
                "",
            ),
            "DISCOVERY": (
                _ins(1, f"Everything clicks the moment you apply one simple shift to {short_topic}."),
                _vis("clear breakthrough aha-moment, bright warm illumination", 1),
                "Smooth pull-back zoom revealing structured clarity",
                "The Real Shift",
            ),
            "NEW PARADIGM": (
                _ins(1, f"Structured {short_topic} replaces noise with clear repeatable inputs."),
                _vis("clean modern workflow transformation in action", 1),
                "Cinematic pull-out shot revealing balanced framing",
                "Structured Clarity",
            ),
            "DEMONSTRATION": (
                _ins(2, f"Watch how a real example turns {short_topic} into step-by-step momentum."),
                _vis("hands-on practical demonstration scene in action", 2),
                "Upward tilt following natural light motion",
                "In Practice",
            ),
            "FRAMEWORK STEP 1": (
                _ins(2, f"Start {short_topic} by isolating one concrete goal instead of tackling everything at once."),
                _vis("focused step one execution closeup", 2),
                "Slow vertical tilt up across foreground detail",
                "",
            ),
            "FRAMEWORK STEP 2": (
                _ins(3, f"Next, pair {short_topic} with fast feedback loops so progress stays measurable."),
                _vis("collaborative step two refinement scene", 3),
                "Smooth leftward tracking motion with parallax",
                "",
            ),
            "TRANSFORMATION": (
                _ins(4, f"Suddenly {short_topic} clicks intuitively — turning hesitation into real confidence."),
                _vis("energized positive transformation in bright natural light", 4),
                "Gentle tracking motion into golden hour light",
                "",
            ),
            "REAL APPLICATION": (
                _ins(4, f"In practice, consistent {short_topic} builds lasting results without extra chaos."),
                _vis("real-world application outcome and impact", 4),
                "Gradual zoom-in highlighting authentic result",
                "Real Outcome",
            ),
            "PITFALL FIX": (
                _ins(5, f"Avoid cluttering {short_topic} — keep every step sharp and intentional."),
                _vis("clean uncluttered minimalist composition", 5),
                "Subtle zoom-in tightening intentional focus",
                "",
            ),
            "KEY NUANCE": (
                _ins(5, f"Mastering {short_topic} comes down to judgment, consistency, and honest review."),
                _vis("thoughtful craftsmanship detail in warm daylight", 5),
                "Slow tracking pan right across balanced light",
                "",
            ),
            "MOMENTUM": (
                _ins(6, f"Take five minutes today to test this {short_topic} insight for yourself."),
                _vis("dynamic action kickoff moment, golden light", 6),
                "Smooth pan right following morning rays",
                "",
            ),
            "SYSTEM OUTCOME": (
                _ins(6, f"Week over week, disciplined {short_topic} compounds into measurable authority."),
                _vis("elevated horizon skyline reflecting steady progress", 6),
                "Gentle downward tilt framing optimistic horizon",
                "",
            ),
            "STRATEGIC RECAP": (
                _ins(7, f"Focus on fundamentals of {short_topic}, measure what works, and iterate cleanly."),
                _vis("coherent wide synthesis view in warm daylight", 7),
                "Pull-back wide establishing shot",
                "",
            ),
            "CONCLUSION & CTA": (
                f"Save this guide on {short_topic[:36]}, try it today, and follow for the next part.",
                _vis("inspiring sunlit closing portrait toward camera"),
                "Smooth pull-out ending with lingering warm glow",
                "Save & Follow",
            ),
            "EXECUTIVE CTA": (
                f"That is how repeatable strategy turns {short_topic[:36]} into impact. Share your take below.",
                _vis("confident sunlit architectural closing frame"),
                "Intentional closing dolly push with editorial polish",
                "Join the Conversation",
            ),
        }

        scenes_out = []
        for idx, dur in enumerate(display_durs):
            role_name, trans_name, cam_move = selected_roles[idx]
            default_item = (
                _ins(idx, f"Moving deeper into {short_topic}, each intentional step makes complex work clearer."),
                f"Photorealistic editorial shot illustrating stage {idx + 1} of {vis_seed}, {style_desc}",
                "Smooth camera glide with soft parallax dust motes",
                "",
            )
            narr, vis_desc, anim, overlay_txt = narrative_bank.get(role_name, default_item)
            scenes_out.append({
                "scene_number": idx + 1,
                "role": role_name,
                "duration_seconds": dur,
                "narration": cls._fit_narration_to_duration(narr, dur),
                "visual_description": strip_markdown(vis_desc)[:220],
                "camera_movement": cam_move,
                "animation_instructions": anim,
                "text_overlay": strip_markdown(overlay_txt)[:42],
                "heading": strip_markdown(overlay_txt or role_name.title())[:60],
                "supporting_text": strip_markdown(narr)[:120],
                "transition": trans_name,
            })

        return {"scenes": scenes_out, "script_source": "cinematic_storyboard"}

    @staticmethod
    def _build_atmosphere_overlay(width: int, height: int, visual_style: str = "cinematic") -> Image.Image:
        """Create a drifting soft bokeh & light-mote RGBA layer larger than frame for live parallax motion."""
        ov_w, ov_h = width + 220, height + 220
        layer = Image.new("RGBA", (ov_w, ov_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)

        if visual_style == "tech_future":
            colors = [(99, 102, 241, 34), (56, 189, 248, 28), (165, 180, 252, 26)]
        elif visual_style == "warm_studio":
            colors = [(251, 191, 36, 36), (253, 186, 116, 28), (255, 247, 237, 24)]
        else:
            colors = [(251, 191, 36, 28), (129, 140, 248, 30), (248, 250, 252, 22)]

        # Deterministic spatial distribution of varied depth orbs
        specs = [
            (0.14, 0.18, 88), (0.82, 0.24, 110), (0.35, 0.42, 64),
            (0.72, 0.56, 94), (0.20, 0.74, 105), (0.86, 0.80, 74),
            (0.52, 0.14, 52), (0.48, 0.86, 82), (0.64, 0.36, 46),
        ]
        for idx, (rx, ry, rad) in enumerate(specs):
            cx = int(ov_w * rx)
            cy = int(ov_h * ry)
            col = colors[idx % len(colors)]
            draw.ellipse([(cx - rad, cy - rad), (cx + rad, cy + rad)], fill=col)

        return layer.filter(ImageFilter.GaussianBlur(radius=28))

    @staticmethod
    def _render_cinematic_scene_backdrop(
        *,
        width: int,
        height: int,
        scene_idx: int,
        visual_style: str,
        seed_text: str,
        scene_role: str = "",
    ) -> Image.Image:
        """Render an atmospheric studio photography-inspired backdrop with multi-depth bokeh, volumetric light rays,
        and subtle environmental storytelling silhouettes when offline or when remote imagery is throttled."""
        palettes = [
            ((12, 18, 36), (34, 46, 92), (251, 191, 36), (99, 102, 241)),
            ((24, 16, 38), (82, 39, 98), (244, 114, 182), (251, 146, 60)),
            ((10, 28, 32), (22, 78, 86), (52, 211, 153), (56, 189, 248)),
            ((26, 20, 18), (84, 52, 34), (251, 191, 36), (245, 158, 11)),
            ((15, 23, 42), (30, 58, 138), (129, 140, 248), (56, 189, 248)),
        ]
        seed = abs(hash(f"{seed_text}:{scene_idx}:{visual_style}"))
        bg1, bg2, warm, cool = palettes[(seed + scene_idx) % len(palettes)]

        img = Image.new("RGB", (width, height), bg1)
        draw = ImageDraw.Draw(img)
        flip = scene_idx % 2 == 1
        for y in range(height):
            t = (y / max(1, height - 1)) if not flip else (1.0 - y / max(1, height - 1))
            r = int(bg1[0] * (1 - t) + bg2[0] * t)
            g = int(bg1[1] * (1 - t) + bg2[1] * t)
            b = int(bg1[2] * (1 - t) + bg2[2] * t)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        lw, lh = max(160, width // 2), max(160, height // 2)
        lights = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lights)

        beam_x = int(lw * (0.2 + ((scene_idx * 0.23) % 0.6)))
        ld.polygon(
            [
                (beam_x - int(lw * 0.16), 0),
                (beam_x + int(lw * 0.12), 0),
                (lw, lh),
                (beam_x + int(lw * 0.25), lh),
            ],
            fill=(*warm, 34),
        )
        for b_i in range(6):
            bx = int(lw * (((b_i * 0.19 + scene_idx * 0.17) % 0.85) + 0.08))
            by = int(lh * (((b_i * 0.23 + scene_idx * 0.13) % 0.82) + 0.09))
            rad = int(min(lw, lh) * (0.09 + (b_i % 3) * 0.06))
            col = warm if b_i % 2 == 0 else cool
            ld.ellipse([(bx - rad, by - rad), (bx + rad, by + rad)], fill=(*col, 55 if b_i % 2 == 0 else 42))

        lights = lights.filter(ImageFilter.GaussianBlur(radius=max(16, int(min(lw, lh) * 0.055))))
        lights = lights.resize((width, height), Image.Resampling.BILINEAR)
        composed = Image.alpha_composite(img.convert("RGBA"), lights)

        # Subject-matched atmospheric silhouettes & architectural depth (never PowerPoint cards/text)
        motif_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        md = ImageDraw.Draw(motif_layer)
        low_desc = f"{scene_role} {seed_text}".lower()
        cx, cy = width // 2, int(height * 0.46)
        u = int(min(width, height))

        win_w, win_h = int(width * 0.48), int(height * 0.56)
        wx0 = int(width * (0.08 if scene_idx % 2 == 0 else 0.44))
        wy0 = int(height * 0.10)
        for pane_i in range(2):
            px = wx0 + pane_i * (win_w // 2 + 12)
            md.rectangle([(px, wy0), (px + win_w // 2 - 8, wy0 + win_h)], fill=(*cool, 16), outline=(255, 255, 255, 20), width=1)

        if any(k in low_desc for k in ("laptop", "interface", "prompt", "screen", "discovery", "demo")):
            scr_w, scr_h = int(u * 0.54), int(u * 0.34)
            sx1, sy1 = cx - scr_w // 2, cy - scr_h // 2 - int(u * 0.03)
            md.rounded_rectangle([(sx1, sy1), (sx1 + scr_w, sy1 + scr_h)], radius=18, fill=(14, 22, 42, 175), outline=(*cool, 140), width=3)
            for li in range(3):
                lw_i = int(scr_w * (0.65 - li * 0.14))
                ly_i = sy1 + int(scr_h * (0.28 + li * 0.18))
                bar_col = warm if li == 0 else cool
                md.rounded_rectangle([(sx1 + 36, ly_i), (sx1 + 36 + lw_i, ly_i + 12)], radius=6, fill=(*bar_col, 150))
            base_y = sy1 + scr_h + 6
            md.polygon(
                [(sx1 - 36, base_y + 34), (sx1 + scr_w + 36, base_y + 34), (sx1 + scr_w, base_y), (sx1, base_y)],
                fill=(22, 32, 54, 185),
                outline=(255, 255, 255, 55),
            )
        elif any(k in low_desc for k in ("network", "workflow", "framework", "system", "agent", "transformation")):
            pts = [
                (cx - int(u * 0.24), cy - int(u * 0.12)),
                (cx, cy - int(u * 0.20)),
                (cx + int(u * 0.24), cy - int(u * 0.08)),
                (cx - int(u * 0.14), cy + int(u * 0.12)),
                (cx + int(u * 0.18), cy + int(u * 0.14)),
            ]
            for a_i in range(len(pts) - 1):
                md.line([pts[a_i], pts[a_i + 1]], fill=(*cool, 115), width=3)
            md.line([pts[0], pts[3]], fill=(*warm, 95), width=2)
            md.line([pts[1], pts[4]], fill=(*cool, 95), width=2)
            for p_i, (px, py) in enumerate(pts):
                col = warm if p_i % 2 == 0 else cool
                md.ellipse([(px - 34, py - 34), (px + 34, py + 34)], fill=(*col, 48))
                md.ellipse([(px - 14, py - 14), (px + 14, py + 14)], fill=(*col, 195), outline=(255, 255, 255, 160), width=2)
        elif any(k in low_desc for k in ("cta", "conclusion", "outcome", "horizon", "momentum", "recap")):
            md.ellipse([(cx - int(u * 0.28), cy - int(u * 0.28)), (cx + int(u * 0.28), cy + int(u * 0.28))], fill=(*warm, 58))
            md.ellipse([(cx - int(u * 0.14), cy - int(u * 0.14)), (cx + int(u * 0.14), cy + int(u * 0.14))], fill=(*warm, 115))
            for st_i in range(7):
                sx = int(width * (0.15 + st_i * 0.115))
                md.line([(sx, int(height * 0.78)), (sx + int(width * 0.04), int(height * 0.22))], fill=(*cool, 65), width=2)
        else:
            desk_y = int(height * 0.64)
            md.rectangle([(0, desk_y), (width, height)], fill=(10, 14, 24, 150))
            md.line([(0, desk_y), (width, desk_y)], fill=(*warm, 90), width=2)
            bk_w, bk_h = int(u * 0.36), int(u * 0.22)
            bx1, by1 = cx - bk_w // 2, desk_y - bk_h // 2
            md.rounded_rectangle([(bx1, by1), (cx - 4, by1 + bk_h)], radius=10, fill=(240, 244, 255, 120), outline=(255, 255, 255, 160))
            md.rounded_rectangle([(cx + 4, by1), (cx + bk_w // 2, by1 + bk_h)], radius=10, fill=(226, 232, 248, 105), outline=(255, 255, 255, 145))
            md.polygon([(int(width * 0.22), 0), (int(width * 0.34), 0), (cx + 120, desk_y), (cx - 180, desk_y)], fill=(*warm, 28))

        motif_layer = motif_layer.filter(ImageFilter.GaussianBlur(radius=1.8))
        composed = Image.alpha_composite(composed, motif_layer).convert("RGB")

        vign = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        vd = ImageDraw.Draw(vign)
        floor_top = int(height * 0.62)
        for y in range(floor_top, height):
            a = int(95 * ((y - floor_top) / max(1, height - floor_top)))
            vd.line([(0, y), (width, y)], fill=(6, 9, 18, a))
        return Image.alpha_composite(composed.convert("RGBA"), vign).convert("RGB")

    @staticmethod
    def _apply_filmic_grade(img: Image.Image, visual_style: str = "cinematic") -> Image.Image:
        """Apply fast cinema contrast, saturation, color tint, and soft radial edge vignette per scene."""
        if visual_style == "tech_future":
            out = ImageEnhance.Contrast(img).enhance(1.10)
            out = ImageEnhance.Color(out).enhance(1.16)
            tint = (15, 25, 65, 24)
        elif visual_style == "warm_studio":
            out = ImageEnhance.Contrast(img).enhance(1.06)
            out = ImageEnhance.Color(out).enhance(1.14)
            tint = (70, 42, 16, 20)
        elif visual_style == "editorial_clean":
            out = ImageEnhance.Contrast(img).enhance(1.04)
            out = ImageEnhance.Color(out).enhance(1.06)
            tint = (20, 24, 34, 10)
        else:  # cinematic
            out = ImageEnhance.Contrast(img).enhance(1.08)
            out = ImageEnhance.Color(out).enhance(1.14)
            tint = (14, 24, 48, 22)

        w, h = out.size
        grade_layer = Image.new("RGBA", (w, h), tint)
        # Soft corner/border optical vignette built at quarter-res for smooth & instant blur
        mw, mh = max(64, w // 4), max(64, h // 4)
        mask = Image.new("L", (mw, mh), 255)
        md = ImageDraw.Draw(mask)
        inset_x, inset_y = int(mw * 0.14), int(mh * 0.14)
        md.ellipse([(inset_x, inset_y), (mw - inset_x, mh - inset_y)], fill=0)
        mask = mask.filter(ImageFilter.GaussianBlur(radius=max(10, int(min(mw, mh) * 0.12)))).resize((w, h), Image.Resampling.BILINEAR)
        vig = Image.new("RGBA", (w, h), (0, 0, 0, 115))
        vig.putalpha(mask)

        rgba = out.convert("RGBA")
        rgba = Image.alpha_composite(rgba, grade_layer)
        rgba = Image.alpha_composite(rgba, vig)
        return rgba.convert("RGB")

    def _try_gemini_omni_clip(self, prompt: str, aspect_ratio: str, dest_mp4: Path) -> bool:
        """Optionally generate native motion video clip via Gemini Omni 1.2 Flash if enabled & configured."""
        if not (config.GEMINI_API_KEY and os.getenv("CREOVA_ENABLE_OMNI_VIDEO", "") == "1"):
            return False
        try:
            resp = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={"x-goog-api-key": config.GEMINI_API_KEY, "Content-Type": "application/json"},
                json={
                    "model": "gemini-omni-1.2-flash",
                    "input": prompt[:500],
                    "response_format": {"type": "video", "aspect_ratio": aspect_ratio},
                },
                timeout=90,
            )
            if resp.status_code == 200:
                body = resp.json()
                b64 = (body.get("output_video") or {}).get("data")
                if not b64:
                    for out in body.get("outputs") or []:
                        if isinstance(out, dict) and out.get("type") == "video" and out.get("data"):
                            b64 = out["data"]
                            break
                if b64:
                    dest_mp4.write_bytes(base64.b64decode(b64))
                    return dest_mp4.exists() and dest_mp4.stat().st_size > 1000
        except Exception as e:
            logger.debug(f"Gemini Omni video clip skipped: {e}")
        return False

    def _generate_scene_visual_image(
        self,
        *,
        visual_description: str,
        pan_w: int,
        pan_h: int,
        scene_idx: int,
        visual_style: str,
        use_remote: bool,
        disabled_providers: Optional[set[str]] = None,
        used_urls: Optional[set[str]] = None,
        scene_role: str = "",
    ) -> tuple[Image.Image, str]:
        """Generate a scene-specific cinematic visual from AI generators (OpenAI/Gemini/HF/FLUX),
        editorial CC0/Pexels photography when AI providers throttle, or layered studio backdrop offline."""
        src = "creova_cinematic_atmosphere"
        img: Optional[Image.Image] = None
        skip = disabled_providers if disabled_providers is not None else set()
        if use_remote:
            art_prompt = (
                f"{visual_description}, ultra crisp cinema photography, realistic lighting, "
                "no text, no captions, no watermark"
            )
            if "openai" not in skip:
                img = self._try_openai_image(art_prompt, pan_w, pan_h)
                if img is not None:
                    src = "openai_cinematic_motion"
                else:
                    skip.add("openai")
            if img is None and "gemini" not in skip:
                img = self._try_gemini_image(art_prompt, pan_w, pan_h)
                if img is not None:
                    src = "gemini_cinematic_motion"
                else:
                    skip.add("gemini")
            if img is None and "hf" not in skip:
                img = self._try_huggingface_image(art_prompt, pan_w, pan_h)
                if img is not None:
                    src = "hf_flux_cinematic_motion"
                else:
                    skip.add("hf")
            if img is None and "flux" not in skip:
                img = self._try_remote_flux(art_prompt, pan_w, pan_h)
                if img is not None:
                    src = "flux_cinematic_motion"
                elif getattr(self, "_last_flux_rate_limited", False):
                    skip.add("flux")
            if img is None and "pexels" not in skip:
                img = self._try_pexels_photo(
                    visual_description,
                    pan_w,
                    pan_h,
                    scene_role=scene_role,
                    scene_idx=scene_idx,
                    used_urls=used_urls,
                )
                if img is not None:
                    src = "pexels_cinematic_motion"
                elif not os.getenv("PEXELS_API_KEY", "").strip():
                    skip.add("pexels")
            if img is None and "openverse" not in skip:
                img = self._try_openverse_editorial_photo(
                    visual_description,
                    pan_w,
                    pan_h,
                    scene_role=scene_role,
                    scene_idx=scene_idx,
                    used_urls=used_urls,
                )
                if img is not None:
                    src = "openverse_cc0_cinematic"

        if img is None:
            img = self._render_cinematic_scene_backdrop(
                width=pan_w,
                height=pan_h,
                scene_idx=scene_idx,
                visual_style=visual_style,
                seed_text=visual_description,
                scene_role=scene_role,
            )
        return img, src

    def generate_video_for_post(
        self,
        *,
        title: str,
        caption: str,
        reel_script: str = "",
        platform: str = "instagram",
        pillar: str = "",
        visual_suggestion: str = "",
        duration_seconds: Optional[float] = None,
        scene_count: Optional[int] = None,
        voiceover_enabled: bool = True,
        voice: str = "professional_female",
        language: str = "en",
        music_enabled: bool = True,
        music_mood: str = "educational",
        visual_style: str = "cinematic",
        background_audio_path: Optional[str] = None,
        use_remote: Optional[bool] = None,
        theme_idx: Optional[int] = None,
        brand_label: Optional[str] = None,
        logo_path: Optional[str] = None,
        allow_image_fallback: bool = False,
    ) -> dict[str, Any]:
        """Generate a cinematic, narrated, music-mixed MP4 Reel/Video with visual-first storytelling,
        dynamic camera motion, parallax atmosphere, color grading, subtle CREOVA watermark, and ffprobe validation.

        Never silently returns a silent video when voiceover_enabled=True, and never silently
        returns a JPEG image when allow_image_fallback=False."""
        target_dur, n_scenes = self._resolve_video_plan_params(platform, duration_seconds, scene_count)

        ffmpeg_exe = self._find_ffmpeg()
        if not ffmpeg_exe:
            if allow_image_fallback:
                logger.warning("ffmpeg not found; falling back to AI image generation.")
                return self.generate_for_post(
                    title=title,
                    caption=caption,
                    platform=platform,
                    pillar=pillar,
                    visual_suggestion=visual_suggestion,
                    use_remote=use_remote,
                    theme_idx=theme_idx,
                    brand_label=brand_label,
                    logo_path=logo_path,
                )
            raise RuntimeError(
                "FFmpeg executable not found. Install FFmpeg or imageio-ffmpeg to generate MP4 videos."
            )

        self.output_dir.mkdir(parents=True, exist_ok=True)
        is_vertical = platform == "instagram"
        width, height = (1080, 1920) if is_vertical else (1280, 720)
        aspect_ratio = "9:16" if is_vertical else "16:9"
        # ~12% extra pixel margin around each scene for smooth camera tracking, zoom, and tilt motion
        pan_w, pan_h = (width + 128, height + 228) if is_vertical else (width + 154, height + 86)
        transition_dur = 0.45

        if use_remote is None:
            use_remote = os.getenv("CREOVA_DISABLE_REMOTE_MEDIA", "") != "1"

        clip_durs, display_durs = self._allocate_scene_durations(
            total_duration=target_dur,
            scene_count=n_scenes,
            platform=platform,
            transition_dur=transition_dur,
        )
        storyboard = self._build_video_storyboard(
            title=title,
            caption=caption,
            reel_script=reel_script,
            platform=platform,
            pillar=pillar,
            visual_suggestion=visual_suggestion,
            display_durs=display_durs,
            language=language,
            visual_style=visual_style,
            use_remote=use_remote,
        )
        scenes = storyboard["scenes"]
        norm_mood = background_music_engine.normalize_mood(music_mood)

        filename = f"ai_{platform}_{uuid.uuid4().hex[:10]}.mp4"
        dest = self.output_dir / filename

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = Path(tmpdir)

                # 1. Generate spoken AI voiceover first (raises VoiceoverGenerationError if TTS fails — never faked!)
                narration_wav: Optional[Path] = None
                vo_providers: list[str] = []
                if voiceover_enabled:
                    vo_info = voiceover_engine.synthesize_storyboard_audio(
                        scenes=scenes,
                        clip_durs=clip_durs,
                        transition_dur=transition_dur,
                        work_dir=tmp_path,
                        voice=voice,
                        language=language,
                        mood_style=norm_mood,
                        ffmpeg_exe=ffmpeg_exe,
                        lock_total_duration=target_dur if duration_seconds is not None else None,
                    )
                    narration_wav = vo_info["wav_path"]
                    clip_durs = vo_info["clip_durations"]
                    vo_providers = vo_info["providers_used"]

                actual_timeline_dur = round(sum(clip_durs) - (n_scenes - 1) * transition_dur, 3)

                # 2. Resolve optional royalty-free background music matching selected mood
                music_wav: Optional[Path] = None
                music_source: Optional[str] = None
                if music_enabled:
                    m_info = background_music_engine.resolve_music_track(
                        mood=norm_mood,
                        duration_seconds=actual_timeline_dur,
                        work_dir=tmp_path,
                        explicit_path=background_audio_path,
                    )
                    music_wav = m_info["path"]
                    music_source = m_info["source"]

                # 3. Mix audio streams cleanly into AAC before muxing with video
                mixed_m4a: Optional[Path] = None
                if narration_wav or music_wav:
                    mixed_m4a = tmp_path / "audio_mixed.m4a"
                    background_music_engine.mix_audio_tracks(
                        ffmpeg_exe=ffmpeg_exe,
                        narration_wav=narration_wav,
                        music_wav=music_wav,
                        target_duration=actual_timeline_dur,
                        dest_m4a=mixed_m4a,
                        music_volume=0.16,
                    )

                # 4. Generate scene-specific cinematic visuals or native Gemini Omni video clips when enabled
                disabled_providers: set[str] = set()
                used_urls: set[str] = set()
                scene_results: dict[int, tuple[Image.Image, str]] = {}
                omni_clips: dict[int, Path] = {}
                omni_enabled = use_remote and bool(config.GEMINI_API_KEY) and os.getenv("CREOVA_ENABLE_OMNI_VIDEO", "") == "1"
                for s_idx, sc in enumerate(scenes):
                    if omni_enabled and "gemini_omni" not in disabled_providers:
                        omni_path = tmp_path / f"omni_scene_{s_idx}.mp4"
                        if self._try_gemini_omni_clip(sc["visual_description"], aspect_ratio, omni_path):
                            omni_clips[s_idx] = omni_path
                        else:
                            disabled_providers.add("gemini_omni")
                    if s_idx in omni_clips:
                        scene_results[s_idx] = (
                            Image.new("RGB", (pan_w, pan_h), (12, 18, 36)),
                            "gemini_omni_video",
                        )
                        continue
                    scene_results[s_idx] = self._generate_scene_visual_image(
                        visual_description=sc["visual_description"],
                        pan_w=pan_w,
                        pan_h=pan_h,
                        scene_idx=s_idx,
                        visual_style=visual_style,
                        use_remote=use_remote,
                        disabled_providers=disabled_providers,
                        used_urls=used_urls,
                        scene_role=sc.get("role") or "",
                    )
                    if use_remote and s_idx < n_scenes - 1:
                        time.sleep(0.3)

                scene_sources = [scene_results[i][1] for i in range(n_scenes)]
                primary_source = next((s for s in scene_sources if s != "creova_cinematic_atmosphere"), scene_sources[0])

                font_overlay = _load_font(bold=True, size=34 if is_vertical else 28)
                margin_pan_x = (pan_w - width) // 2
                margin_pan_y = (pan_h - height) // 2

                scene_files: list[str] = []
                for s_idx, sc in enumerate(scenes):
                    frame = scene_results[s_idx][0].copy()

                    # Draw sparse minimal lower-third kinetic text ONLY when storyboard specifies useful overlay
                    overlay_txt = (sc.get("text_overlay") or "").strip()
                    if overlay_txt:
                        rgba_f = frame.convert("RGBA")
                        txt_layer = Image.new("RGBA", (pan_w, pan_h), (0, 0, 0, 0))
                        td = ImageDraw.Draw(txt_layer)
                        wrapped = textwrap.wrap(overlay_txt, width=22 if is_vertical else 34)[:2]
                        tbox = td.multiline_textbbox((0, 0), "\n".join(wrapped), font=font_overlay, spacing=8)
                        tw = tbox[2] - tbox[0]
                        th = tbox[3] - tbox[1]
                        pill_px = 26
                        pill_py = 14
                        box_w = tw + pill_px * 2
                        box_h = th + pill_py * 2
                        # Place safely inside crop zone near lower third without obscuring focal center or watermark
                        bx1 = (pan_w - box_w) // 2
                        by1 = (pan_h - margin_pan_y - int(height * 0.16)) - box_h
                        td.rounded_rectangle(
                            [(bx1, by1), (bx1 + box_w, by1 + box_h)],
                            radius=20,
                            fill=(10, 15, 28, 165),
                            outline=(255, 255, 255, 70),
                            width=1,
                        )
                        td.multiline_text(
                            (bx1 + pill_px, by1 + pill_py),
                            "\n".join(wrapped),
                            fill=(248, 250, 252, 245),
                            font=font_overlay,
                            align="center",
                            spacing=8,
                        )
                        frame = Image.alpha_composite(rgba_f, txt_layer).convert("RGB")

                    sf = tmp_path / f"scene_{s_idx}.png"
                    frame = self._apply_filmic_grade(frame, visual_style=visual_style)
                    frame.save(sf, "PNG")
                    scene_files.append(str(sf))

                # 5. Build animated parallax bokeh layer + small non-intrusive CREOVA branding overlay
                atm_path = tmp_path / "atmosphere_parallax.png"
                self._build_atmosphere_overlay(width, height, visual_style=visual_style).save(atm_path, "PNG")

                wm_path = tmp_path / "watermark_subtle.png"
                self._build_watermark_overlay(
                    width,
                    height,
                    brand_label=brand_label,
                    logo_path=logo_path,
                    subtle=True,
                ).save(wm_path, "PNG")

                # 6. Assemble FFmpeg filtergraph with genuine per-scene camera movement + transitions + grading + parallax + branding
                inputs: list[str] = []
                filters: list[str] = []
                dx = pan_w - width
                dy = pan_h - height

                for i, (sf, cdur, sc) in enumerate(zip(scene_files, clip_durs, scenes)):
                    if i in omni_clips:
                        inputs.extend(["-stream_loop", "-1", "-i", str(omni_clips[i])])
                        filters.append(
                            f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                            f"crop={width}:{height},setsar=1,trim=duration={cdur:.3f},setpts=PTS-STARTPTS,"
                            f"fps=24,format=yuv420p[z{i}]"
                        )
                        continue
                    cam = sc.get("camera_movement") or "pan_right"
                    frames = max(24, int(round(cdur * 24)))
                    if cam in ("zoom_in", "dolly_push"):
                        inputs.append("-i")
                        inputs.append(sf)
                        step_z = 0.10 / max(1, frames)
                        filters.append(
                            f"[{i}:v]zoompan=z='min(1.0+on*{step_z:.6f},1.10)':"
                            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:fps=24:s={width}x{height},"
                            f"setsar=1,format=yuv420p[z{i}]"
                        )
                    elif cam == "zoom_out":
                        inputs.append("-i")
                        inputs.append(sf)
                        step_z = 0.10 / max(1, frames)
                        filters.append(
                            f"[{i}:v]zoompan=z='max(1.10-on*{step_z:.6f},1.0)':"
                            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:fps=24:s={width}x{height},"
                            f"setsar=1,format=yuv420p[z{i}]"
                        )
                    else:
                        inputs.extend(["-loop", "1", "-framerate", "24", "-t", f"{cdur:.3f}", "-i", sf])
                        if cam == "pan_right":
                            cx_e = f"'{dx}*(0.06+0.88*min(1,t/{cdur:.3f}))'"
                            cy_e = f"'{dy}*0.5'"
                        elif cam == "pan_left":
                            cx_e = f"'{dx}*(0.94-0.88*min(1,t/{cdur:.3f}))'"
                            cy_e = f"'{dy}*0.5'"
                        elif cam == "tilt_up":
                            cx_e = f"'{dx}*0.5'"
                            cy_e = f"'{dy}*(0.92-0.84*min(1,t/{cdur:.3f}))'"
                        else:  # tilt_down
                            cx_e = f"'{dx}*0.5'"
                            cy_e = f"'{dy}*(0.08+0.84*min(1,t/{cdur:.3f}))'"
                        filters.append(
                            f"[{i}:v]crop={width}:{height}:{cx_e}:{cy_e},setsar=1,format=yuv420p[z{i}]"
                        )

                atm_idx = len(scene_files)
                wm_idx = atm_idx + 1
                inputs.extend(["-loop", "1", "-framerate", "24", "-t", f"{actual_timeline_dur:.3f}", "-i", str(atm_path)])
                inputs.extend(["-i", str(wm_path)])

                audio_in_idx: Optional[int] = None
                if mixed_m4a is not None:
                    audio_in_idx = wm_idx + 1
                    inputs.extend(["-i", str(mixed_m4a)])

                # Chain dynamic transitions cleanly
                prev = "[z0]"
                running = clip_durs[0]
                for i in range(1, n_scenes):
                    offset = round(running - transition_dur, 3)
                    nxt = f"[v{i}]" if i < n_scenes - 1 else "[vseq]"
                    trans_name = scenes[i].get("transition") or "dissolve"
                    filters.append(
                        f"{prev}[z{i}]xfade=transition={trans_name}:duration={transition_dur}:offset={offset}{nxt}"
                    )
                    running = offset + clip_durs[i]
                    prev = nxt

                # Drifting environmental parallax bokeh + subtle CREOVA watermark
                filters.append(
                    f"[{atm_idx}:v]crop={width}:{height}:'110+45*sin(t*0.35)':'mod(t*14,180)',format=rgba[atm_drift]"
                )
                filters.append("[vseq][atm_drift]overlay=0:0:shortest=1[vpar]")
                filters.append(f"[vpar][{wm_idx}:v]overlay=0:0:shortest=0,format=yuv420p[vout]")

                cmd = [ffmpeg_exe, "-y", *inputs, "-filter_complex", ";".join(filters), "-map", "[vout]"]
                if audio_in_idx is not None:
                    cmd.extend(["-map", f"{audio_in_idx}:a", "-c:a", "copy", "-shortest"])

                cmd.extend([
                    "-r", "24",
                    "-c:v", "libx264",
                    "-preset", "ultrafast",
                    "-crf", "21",
                    "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart",
                    "-threads", "0",
                    str(dest),
                ])

                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
                if proc.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
                    raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr[-350:]}")
                with open(dest, "rb") as f:
                    header = f.read(32)
                if b"ftyp" not in header:
                    raise RuntimeError("Generated output is not a valid MP4 container (missing ftyp box).")

            probe = self.probe_video(str(dest), ffmpeg_exe=ffmpeg_exe)
            actual_dur = float(probe.get("duration") or 0.0)
            if abs(actual_dur - actual_timeline_dur) > 0.85:
                raise RuntimeError(
                    f"Rendered MP4 duration mismatch: expected {actual_timeline_dur}s, got {actual_dur}s."
                )
            if probe.get("width") != width or probe.get("height") != height:
                raise RuntimeError(
                    f"Rendered MP4 resolution mismatch: expected {width}x{height}, got {probe.get('width')}x{probe.get('height')}."
                )
            if (voiceover_enabled or music_enabled) and not probe.get("has_audio"):
                raise RuntimeError("Audio stream missing in rendered MP4 when audio was enabled.")

            script_summary = "\n".join(
                f"Scene {sc['scene_number']} ({sc['duration_seconds']}s · {sc['camera_movement']}): {sc['narration']}"
                for sc in scenes
            )
            return {
                "filename": filename,
                "media_path": str(dest),
                "media_url": f"/uploads/{filename}",
                "media_type": "reel" if platform == "instagram" else "video",
                "mime_type": "video/mp4",
                "width": width,
                "height": height,
                "aspect_ratio": aspect_ratio,
                "duration_seconds": actual_dur,
                "requested_duration_seconds": target_dur,
                "scene_count": n_scenes,
                "voiceover_enabled": voiceover_enabled,
                "voice": voice if voiceover_enabled else None,
                "language": language,
                "voiceover_providers": vo_providers,
                "music_enabled": music_enabled,
                "music_mood": norm_mood if music_enabled else None,
                "music_source": music_source,
                "visual_style": visual_style,
                "has_audio": bool(probe.get("has_audio")),
                "audio_codec": probe.get("audio_codec"),
                "script": scenes,
                "reel_script_text": script_summary,
                "video_metadata": probe,
                "size_bytes": dest.stat().st_size,
                "generator_source": primary_source,
            }
        except VoiceoverGenerationError:
            if dest.exists():
                dest.unlink(missing_ok=True)
            raise
        except Exception as e:
            if dest.exists():
                dest.unlink(missing_ok=True)
            if allow_image_fallback:
                logger.warning(f"Video generation failed ({e}); falling back to JPEG image.")
                return self.generate_for_post(
                    title=title,
                    caption=caption,
                    platform=platform,
                    pillar=pillar,
                    visual_suggestion=visual_suggestion,
                    use_remote=use_remote,
                    theme_idx=theme_idx,
                    brand_label=brand_label,
                    logo_path=logo_path,
                )
            raise RuntimeError(f"MP4 video generation failed: {e}") from e


ai_media_generator = AIMediaGenerator()
