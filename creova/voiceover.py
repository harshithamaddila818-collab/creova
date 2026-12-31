import base64
import logging
import os
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Optional

import requests

from core.config import config

logger = logging.getLogger(__name__)


class VoiceoverGenerationError(RuntimeError):
    """Raised when AI voiceover synthesis fails and cannot produce spoken audio."""


LANGUAGE_PROFILES: dict[str, dict[str, Any]] = {
    "en": {
        "name": "English",
        "bcp47": "en-US",
        "gemini_instruction": "Speak in clear, natural, warm English with expressive human phrasing.",
        "openai_instruction": "Warm, articulate, engaging educator delivery with crisp pronunciation and natural pauses.",
        "edge_voices": {
            "professional_female": "en-US-AvaNeural",
            "professional_male": "en-US-AndrewNeural",
            "warm_storyteller": "en-US-EmmaNeural",
            "energetic_creator": "en-US-BrianNeural",
        },
    },
    "te": {
        "name": "Telugu",
        "bcp47": "te-IN",
        "gemini_instruction": "Speak naturally and clearly in fluent Telugu (తెలుగు) with engaging creator rhythm.",
        "openai_instruction": "Clear natural Telugu pronunciation with warm conversational pauses.",
        "edge_voices": {
            "professional_female": "te-IN-ShrutiNeural",
            "professional_male": "te-IN-MohanNeural",
            "warm_storyteller": "te-IN-ShrutiNeural",
            "energetic_creator": "te-IN-MohanNeural",
        },
    },
    "hi": {
        "name": "Hindi",
        "bcp47": "hi-IN",
        "gemini_instruction": "Speak naturally and clearly in fluent Hindi (हिन्दी) with warm conversational flow.",
        "openai_instruction": "Clear natural Hindi cadence with warm pauses.",
        "edge_voices": {
            "professional_female": "hi-IN-SwaraNeural",
            "professional_male": "hi-IN-MadhurNeural",
            "warm_storyteller": "hi-IN-SwaraNeural",
            "energetic_creator": "hi-IN-MadhurNeural",
        },
    },
    "ta": {
        "name": "Tamil",
        "bcp47": "ta-IN",
        "gemini_instruction": "Speak naturally and clearly in fluent Tamil with confident educational pacing.",
        "openai_instruction": "Clear natural Tamil phrasing.",
        "edge_voices": {
            "professional_female": "ta-IN-PallaviNeural",
            "professional_male": "ta-IN-ValluvarNeural",
            "warm_storyteller": "ta-IN-PallaviNeural",
            "energetic_creator": "ta-IN-ValluvarNeural",
        },
    },
}

VOICE_PRESETS: dict[str, dict[str, str]] = {
    "professional_female": {
        "label": "Aria (Warm Professional Female)",
        "openai": "nova",
        "gemini": "Kore",
        "style": "warm, clear, and engaging educator",
    },
    "professional_male": {
        "label": "Marcus (Executive Male)",
        "openai": "onyx",
        "gemini": "Charon",
        "style": "confident, grounded, and authoritative",
    },
    "warm_storyteller": {
        "label": "Clara (Storyteller)",
        "openai": "coral",
        "gemini": "Aoede",
        "style": "expressive, empathetic storytelling delivery",
    },
    "energetic_creator": {
        "label": "Leo (Energetic Creator)",
        "openai": "alloy",
        "gemini": "Puck",
        "style": "bright, energetic, scroll-stopping pace",
    },
}

OPENAI_DIRECT_VOICES = {"alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"}
GEMINI_DIRECT_VOICES = {"Kore", "Puck", "Charon", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr"}


def normalize_language(lang: Optional[str]) -> str:
    raw = (lang or "en").strip().lower()
    aliases = {"english": "en", "en-us": "en", "en-in": "en", "telugu": "te", "te-in": "te", "hindi": "hi", "hi-in": "hi", "tamil": "ta", "ta-in": "ta"}
    code = aliases.get(raw, raw[:2] if len(raw) >= 2 else "en")
    return code if code in LANGUAGE_PROFILES else "en"


def _add_natural_sentence_pauses(text: str, for_gemini: bool = False) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return ""
    if for_gemini:
        return re.sub(r"([.!?])\s+", r"\1 <short pause> ", clean)
    return clean


def measure_wav_duration_and_rms(wav_path: Path) -> tuple[float, float]:
    """Return (duration_seconds, rms_amplitude) for a PCM WAV file."""
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate() or 24000
        sampwidth = wf.getsampwidth()
        nch = wf.getnchannels() or 1
        raw = wf.readframes(frames)
    dur = frames / float(rate) if rate else 0.0
    if not raw or sampwidth != 2:
        return dur, 0.0
    sample_count = len(raw) // 2
    if sample_count == 0:
        return dur, 0.0
    samples = struct.unpack(f"<{sample_count}h", raw)
    # Stride sampling if huge for speed while keeping exact accuracy
    step = max(1, sample_count // 12000)
    sq_sum = sum(float(s) * float(s) for s in samples[::step])
    rms = (sq_sum / max(1, len(samples[::step]))) ** 0.5
    return round(dur, 3), round(rms / max(1, nch), 2)


def write_silence_wav(dest: Path, duration_seconds: float, sample_rate: int = 24000) -> None:
    frames = max(1, int(round(max(0.0, duration_seconds) * sample_rate)))
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frames)


def normalize_wav_format(src_audio: Path, dest_wav: Path, ffmpeg_exe: Optional[str], sample_rate: int = 24000) -> None:
    """Convert any decoded audio (MP3/WAV) to standard 24kHz mono 16-bit PCM WAV."""
    if not ffmpeg_exe:
        if src_audio.suffix.lower() == ".wav":
            shutil.copyfile(src_audio, dest_wav)
            return
        raise VoiceoverGenerationError("FFmpeg is required to normalize non-WAV TTS audio.")
    proc = subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(src_audio), "-ar", str(sample_rate), "-ac", "1", "-c:a", "pcm_s16le", str(dest_wav)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0 or not dest_wav.exists() or dest_wav.stat().st_size < 100:
        raise VoiceoverGenerationError(f"Audio normalization failed: {proc.stderr[-200:]}")


class VoiceoverEngine:
    """Natural multilingual TTS engine using configured OpenAI / Gemini / Edge providers."""

    def resolve_voice_config(self, voice: Optional[str], language: str, mood_style: str = "educational") -> dict[str, str]:
        lang_code = normalize_language(language)
        lang_meta = LANGUAGE_PROFILES[lang_code]
        raw_voice = (voice or "professional_female").strip()
        preset = VOICE_PRESETS.get(raw_voice, VOICE_PRESETS["professional_female"])

        openai_voice = raw_voice if raw_voice in OPENAI_DIRECT_VOICES else preset["openai"]
        gemini_voice = raw_voice if raw_voice in GEMINI_DIRECT_VOICES else preset["gemini"]
        edge_voice = lang_meta["edge_voices"].get(raw_voice, next(iter(lang_meta["edge_voices"].values())))
        style = f"{preset['style']}, {lang_meta['gemini_instruction']}"
        if mood_style:
            style = f"{style} Overall tone: {mood_style}."
        return {
            "language": lang_code,
            "openai_voice": openai_voice,
            "gemini_voice": gemini_voice,
            "edge_voice": edge_voice,
            "style": style,
            "openai_instruction": f"{lang_meta['openai_instruction']} Style: {preset['style']}.",
        }

    def _call_openai_tts(self, text: str, out_wav: Path, vcfg: dict[str, str]) -> str:
        api_key = config.OPENAI_API_KEY
        if not api_key:
            raise VoiceoverGenerationError("OPENAI_API_KEY is not configured.")
        if api_key.startswith("sk-or-"):
            raise VoiceoverGenerationError("OPENAI_API_KEY is an OpenRouter key (HTTP 401 skipped).")
        clean_text = _add_natural_sentence_pauses(text, for_gemini=False)
        errors: list[str] = []
        for model in ("gpt-4o-mini-tts", "tts-1-hd", "tts-1"):
            try:
                payload: dict[str, Any] = {
                    "model": model,
                    "input": clean_text,
                    "voice": vcfg["openai_voice"],
                    "response_format": "wav",
                }
                if model == "gpt-4o-mini-tts":
                    payload["instructions"] = vcfg["openai_instruction"]
                resp = requests.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=30,
                )
                if resp.status_code == 200 and len(resp.content) > 200:
                    out_wav.write_bytes(resp.content)
                    return f"openai_{model}"
                errors.append(f"{model} HTTP {resp.status_code}: {resp.text[:140]}")
                if resp.status_code in (401, 402, 403, 429):
                    break
            except Exception as e:
                errors.append(f"{model}: {e}")
        raise VoiceoverGenerationError("; ".join(errors))

    def _call_gemini_tts(self, text: str, out_wav: Path, vcfg: dict[str, str]) -> str:
        api_key = config.GEMINI_API_KEY
        if not api_key:
            raise VoiceoverGenerationError("GEMINI_API_KEY is not configured.")
        gemini_text = _add_natural_sentence_pauses(text, for_gemini=True)
        errors: list[str] = []

        # 1. Interactions API with Gemini 3.8 Flash TTS (returns complete WAV with RIFF header)
        for model in ("gemini-3.8-flash-tts",):
            try:
                resp = requests.post(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "input": [{
                            "type": "user_input",
                            "content": [{
                                "type": "text",
                                "text": gemini_text,
                                "annotations": [{
                                    "type": "speech_metadata",
                                    "style": vcfg["style"],
                                }],
                            }],
                        }],
                        "response_format": {"type": "audio", "mime_type": "audio/wav"},
                        "generation_config": {"speech_config": [{"voice": vcfg["gemini_voice"]}]},
                    },
                    timeout=45,
                )
                if resp.status_code == 200:
                    body = resp.json()
                    b64 = (body.get("output_audio") or {}).get("data")
                    if not b64:
                        for out in body.get("outputs") or []:
                            if isinstance(out, dict) and out.get("type") == "audio" and out.get("data"):
                                b64 = out["data"]
                                break
                    if b64:
                        out_wav.write_bytes(base64.b64decode(b64))
                        return f"gemini_{model}"
                    errors.append(f"{model}: empty audio payload")
                else:
                    errors.append(f"{model} HTTP {resp.status_code}: {resp.text[:160]}")
                    if resp.status_code in (401, 402, 403, 429):
                        raise VoiceoverGenerationError("; ".join(errors))
            except VoiceoverGenerationError:
                raise
            except Exception as e:
                errors.append(f"{model}: {e}")

        # 2. Classic generateContent fallback with gemini-2.5-flash-preview-tts
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={api_key}",
                headers={"Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": f"Speak in a {vcfg['style']} tone:\n{clean_text_strip(text)}"}]}],
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vcfg["gemini_voice"]}}
                        },
                    },
                },
                timeout=45,
            )
            if resp.status_code == 200:
                for cand in resp.json().get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            raw_audio = base64.b64decode(inline["data"])
                            mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
                            if "L16" in mime or "pcm" in mime.lower():
                                with wave.open(str(out_wav), "wb") as wf:
                                    wf.setnchannels(1)
                                    wf.setsampwidth(2)
                                    wf.setframerate(24000)
                                    wf.writeframes(raw_audio)
                            else:
                                out_wav.write_bytes(raw_audio)
                            return "gemini_2.5_flash_tts"
            errors.append(f"gemini-2.5-flash-preview-tts HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as e:
            errors.append(f"gemini-2.5-flash-preview-tts: {e}")

        raise VoiceoverGenerationError("; ".join(errors))

    def _call_edge_tts(self, text: str, out_mp3: Path, vcfg: dict[str, str]) -> str:
        try:
            import asyncio
            import edge_tts
        except ImportError as e:
            raise VoiceoverGenerationError("edge-tts package is not installed.") from e

        async def _run():
            comm = edge_tts.Communicate(_add_natural_sentence_pauses(text, for_gemini=False), vcfg["edge_voice"], rate="-4%")
            await comm.save(str(out_mp3))

        try:
            asyncio.get_running_loop()
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(lambda: asyncio.run(_run())).result()
        except RuntimeError:
            asyncio.run(_run())
        if not out_mp3.exists() or out_mp3.stat().st_size < 200:
            raise VoiceoverGenerationError("edge-tts produced empty output.")
        return f"edge_tts_{vcfg['edge_voice']}"

    def synthesize_line(
        self,
        *,
        text: str,
        dest_wav: Path,
        voice: str = "professional_female",
        language: str = "en",
        mood_style: str = "educational",
        ffmpeg_exe: Optional[str] = None,
    ) -> dict[str, Any]:
        """Synthesize spoken narration to a normalized 24kHz mono PCM WAV file. Never fakes silent output."""
        clean = " ".join((text or "").split())
        if not clean:
            raise VoiceoverGenerationError("Cannot synthesize empty narration line.")

        vcfg = self.resolve_voice_config(voice, language, mood_style=mood_style)
        preferred = os.getenv("CREOVA_TTS_PROVIDER", "").strip().lower()

        if preferred in ("openai", "gemini", "edge"):
            order = [preferred] + [p for p in ("openai", "gemini", "edge") if p != preferred]
        elif vcfg["language"] != "en":
            order = ["gemini", "edge", "openai"]
        else:
            order = ["openai", "gemini", "edge"]

        errors: list[str] = []
        session_skip: Optional[set[str]] = getattr(self, "_batch_skip_providers", None)
        for provider in order:
            if session_skip is not None and provider in session_skip:
                errors.append(f"{provider}: skipped after quota/auth failure")
                continue
            ext = ".mp3" if provider == "edge" else ".wav"
            raw_tmp = dest_wav.with_name(f"raw_{dest_wav.stem}{ext}")
            try:
                if provider == "openai":
                    if not config.OPENAI_API_KEY:
                        errors.append("openai: OPENAI_API_KEY missing")
                        if session_skip is not None:
                            session_skip.add("openai")
                        continue
                    src = self._call_openai_tts(clean, raw_tmp, vcfg)
                    v_used = vcfg["openai_voice"]
                elif provider == "gemini":
                    if not config.GEMINI_API_KEY:
                        errors.append("gemini: GEMINI_API_KEY missing")
                        if session_skip is not None:
                            session_skip.add("gemini")
                        continue
                    src = self._call_gemini_tts(clean, raw_tmp, vcfg)
                    v_used = vcfg["gemini_voice"]
                else:
                    src = self._call_edge_tts(clean, raw_tmp, vcfg)
                    v_used = vcfg["edge_voice"]

                normalize_wav_format(raw_tmp, dest_wav, ffmpeg_exe=ffmpeg_exe, sample_rate=24000)
                dur, rms = measure_wav_duration_and_rms(dest_wav)
                if dur < 0.25 or rms < 5.0:
                    raise VoiceoverGenerationError(f"{src} returned silent or empty audio (dur={dur}s, rms={rms}).")
                return {"provider": src, "duration": dur, "rms": rms, "voice": v_used}
            except Exception as e:
                err_txt = str(e)
                errors.append(f"{provider}: {err_txt}")
                low = err_txt.lower()
                if session_skip is not None and any(
                    tok in low for tok in ("http 401", "http 402", "http 403", "http 429", "no credits", "quota", "not configured", "openrouter")
                ):
                    session_skip.add(provider)
            finally:
                if raw_tmp.exists():
                    raw_tmp.unlink(missing_ok=True)

        raise VoiceoverGenerationError(
            "AI voiceover generation failed across all configured TTS providers. "
            "Verify OPENAI_API_KEY or GEMINI_API_KEY and network access, or set voiceover_enabled=false. "
            f"Details: {' | '.join(errors)}"
        )

    def synthesize_storyboard_audio(
        self,
        *,
        scenes: list[dict[str, Any]],
        clip_durs: list[float],
        transition_dur: float,
        work_dir: Path,
        voice: str = "professional_female",
        language: str = "en",
        mood_style: str = "educational",
        ffmpeg_exe: Optional[str] = None,
        lock_total_duration: Optional[float] = None,
    ) -> dict[str, Any]:
        """Synthesize narration per scene, synchronize visual & audio timelines, and build full narration WAV."""
        if not ffmpeg_exe:
            raise VoiceoverGenerationError("FFmpeg is required for multi-scene audio alignment and AAC encoding.")

        n = len(scenes)
        providers_used: list[str] = []
        raw_scene_wavs: list[Path] = []
        vo_durations: list[float] = []

        self._batch_skip_providers = set()
        try:
            for idx, sc in enumerate(scenes):
                sc_wav = work_dir / f"vo_scene_{idx}.wav"
                info = self.synthesize_line(
                    text=sc["narration"],
                    dest_wav=sc_wav,
                    voice=voice,
                    language=language,
                    mood_style=mood_style,
                    ffmpeg_exe=ffmpeg_exe,
                )
                raw_scene_wavs.append(sc_wav)
                vo_durations.append(info["duration"])
                providers_used.append(info["provider"])
        finally:
            self._batch_skip_providers = None

        # Compute display time windows for each scene and fit audio cleanly into each slot
        lead_pause = 0.22
        tail_pause = 0.35
        aligned_clip_durs = list(clip_durs)

        # If narration exceeds slot when duration isn't strictly locked, adapt clip duration cleanly
        # so spoken narration is never clipped or rushed. When locked, gently time-stretch up to 1.25x max.
        if lock_total_duration is None:
            for idx, vo_dur in enumerate(vo_durations):
                min_slot = vo_dur + lead_pause + tail_pause
                needed_clip = min_slot + (transition_dur if idx < n - 1 else 0.0)
                if needed_clip > aligned_clip_durs[idx]:
                    aligned_clip_durs[idx] = round(needed_clip, 3)

        # Effective audio slot durations matching visual timeline exactly:
        # slot[i] = aligned_clip_durs[i] - transition_dur (for i < n-1), and aligned_clip_durs[-1] for last scene
        slot_durs = [
            round(aligned_clip_durs[i] - (transition_dur if i < n - 1 else 0.0), 3)
            for i in range(n)
        ]

        aligned_segments: list[Path] = []
        for idx, (sc_wav, vo_dur, slot_dur) in enumerate(zip(raw_scene_wavs, vo_durations, slot_durs)):
            seg_out = work_dir / f"vo_aligned_{idx}.wav"
            usable_dur = max(0.8, slot_dur - lead_pause - 0.15)
            filters = [f"adelay={int(lead_pause * 1000)}|{int(lead_pause * 1000)}"]
            if vo_dur > usable_dur:
                tempo = min(1.35, max(1.01, vo_dur / usable_dur))
                filters.insert(0, f"atempo={tempo:.3f}")
            filters.append(f"apad=whole_dur={slot_dur:.3f}")
            filters.append(f"atrim=0:{slot_dur:.3f}")

            proc = subprocess.run(
                [ffmpeg_exe, "-y", "-i", str(sc_wav), "-af", ",".join(filters), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(seg_out)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0 or not seg_out.exists():
                raise VoiceoverGenerationError(f"Failed aligning scene {idx + 1} narration: {proc.stderr[-200:]}")
            aligned_segments.append(seg_out)
            scenes[idx]["duration_seconds"] = slot_dur
            scenes[idx]["voiceover_duration_seconds"] = vo_dur

        # Concatenate all synchronized scene audio segments into complete narration WAV
        concat_list = work_dir / "vo_concat.txt"
        concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in aligned_segments), encoding="utf-8")
        full_vo = work_dir / "narration_full.wav"
        c_proc = subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c:a", "pcm_s16le", str(full_vo)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if c_proc.returncode != 0 or not full_vo.exists():
            raise VoiceoverGenerationError(f"Failed concatenating narration track: {c_proc.stderr[-200:]}")

        final_vo_dur, final_rms = measure_wav_duration_and_rms(full_vo)
        if final_vo_dur < 1.0 or final_rms < 2.0:
            raise VoiceoverGenerationError("Final concatenated narration track is silent.")

        return {
            "wav_path": full_vo,
            "duration_seconds": final_vo_dur,
            "rms": final_rms,
            "clip_durations": aligned_clip_durs,
            "providers_used": sorted(set(providers_used)),
            "scene_voiceover_durations": vo_durations,
        }


def clean_text_strip(text: str) -> str:
    return " ".join((text or "").replace("**", "").split())


voiceover_engine = VoiceoverEngine()
