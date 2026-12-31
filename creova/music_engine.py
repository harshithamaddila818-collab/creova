import logging
import math
import os
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Optional

from core.config import BASE_DIR

logger = logging.getLogger(__name__)

MUSIC_DIR = BASE_DIR / "assets" / "music"

# Original royalty-free ambient harmonic chord progressions (frequencies in Hz)
MOOD_PROFILES: dict[str, dict[str, Any]] = {
    "educational": {
        "label": "Educational (Warm Focused Ambient)",
        "bpm": 72,
        "chords": [
            (261.63, 329.63, 392.00, 493.88),  # Cmaj7
            (220.00, 261.63, 329.63, 392.00),  # Am7
            (174.61, 220.00, 261.63, 349.23),  # Fmaj7
            (196.00, 246.94, 293.66, 329.63),  # G6
        ],
        "pulse_weight": 0.15,
        "brightness": 0.35,
    },
    "inspirational": {
        "label": "Inspirational (Uplifting Swell)",
        "bpm": 80,
        "chords": [
            (293.66, 369.99, 440.00, 554.37),  # Dmaj7
            (220.00, 277.18, 329.63, 440.00),  # A
            (246.94, 293.66, 369.99, 440.00),  # Bm7
            (196.00, 246.94, 293.66, 392.00),  # G
        ],
        "pulse_weight": 0.22,
        "brightness": 0.50,
    },
    "technology": {
        "label": "Technology (Clean Electronic Pulse)",
        "bpm": 96,
        "chords": [
            (164.81, 246.94, 329.63, 493.88),  # Em
            (130.81, 196.00, 261.63, 392.00),  # C
            (196.00, 293.66, 392.00, 587.33),  # G
            (146.83, 220.00, 293.66, 440.00),  # D
        ],
        "pulse_weight": 0.36,
        "brightness": 0.55,
    },
    "professional": {
        "label": "Professional (Executive Minimalist)",
        "bpm": 76,
        "chords": [
            (174.61, 220.00, 261.63, 329.63),  # Fmaj7
            (146.83, 220.00, 261.63, 349.23),  # Dm7
            (233.08, 293.66, 349.23, 440.00),  # Bbmaj7
            (196.00, 261.63, 329.63, 392.00),  # C/G
        ],
        "pulse_weight": 0.12,
        "brightness": 0.30,
    },
    "energetic": {
        "label": "Energetic (Modern Creator Groove)",
        "bpm": 112,
        "chords": [
            (220.00, 261.63, 329.63, 440.00),  # Am
            (174.61, 261.63, 349.23, 440.00),  # F
            (261.63, 329.63, 392.00, 523.25),  # C
            (196.00, 246.94, 293.66, 392.00),  # G
        ],
        "pulse_weight": 0.45,
        "brightness": 0.65,
    },
}


class BackgroundMusicEngine:
    """Provides royalty-free mood background music and mixes it quietly beneath AI narration."""

    @staticmethod
    def normalize_mood(mood: Optional[str]) -> str:
        raw = (mood or "educational").strip().lower()
        return raw if raw in MOOD_PROFILES else "educational"

    def resolve_music_track(
        self,
        *,
        mood: str,
        duration_seconds: float,
        work_dir: Path,
        explicit_path: Optional[str] = None,
    ) -> dict[str, Any]:
        """Return a ready WAV/audio path and attribution metadata.
        Prefers explicit user-supplied or assets/music/<mood>.* tracks; otherwise synthesizes
        an original royalty-free ambient harmonic bed tuned to the requested mood & duration."""
        norm_mood = self.normalize_mood(mood)

        # 1. Explicit path argument or environment variable override
        candidates: list[str] = []
        if explicit_path and explicit_path.strip():
            candidates.append(explicit_path.strip())
        env_mood = os.getenv(f"CREOVA_MUSIC_{norm_mood.upper()}_PATH", "").strip()
        if env_mood:
            candidates.append(env_mood)
        env_global = os.getenv("CREOVA_BG_MUSIC_PATH", "").strip()
        if env_global:
            candidates.append(env_global)

        for cand in candidates:
            if os.path.isfile(cand):
                return {"path": Path(cand), "mood": norm_mood, "source": "user_configured_audio"}

        # 2. User-provided royalty-free file under assets/music/<mood>.(mp3|wav|m4a|ogg)
        if MUSIC_DIR.exists():
            for ext in (".wav", ".mp3", ".m4a", ".ogg"):
                p = MUSIC_DIR / f"{norm_mood}{ext}"
                if p.is_file():
                    return {"path": p, "mood": norm_mood, "source": f"assets_music_{norm_mood}"}

        # 3. Synthesize one seamless 4-chord royalty-free ambient bar cycle (~10-13s), looped cleanly to exact duration
        dest = work_dir / f"bgm_{norm_mood}.wav"
        self._compose_royalty_free_bed(norm_mood, dest_wav=dest)
        return {"path": dest, "mood": norm_mood, "source": f"creova_royalty_free_{norm_mood}"}

    @staticmethod
    def _compose_royalty_free_bed(mood: str, dest_wav: Path, sample_rate: int = 24000) -> None:
        profile = MOOD_PROFILES.get(mood, MOOD_PROFILES["educational"])
        chords = profile["chords"]
        bpm = profile["bpm"]
        pulse_w = profile["pulse_weight"]
        bright = profile["brightness"]

        beat_dur = 60.0 / bpm
        chord_dur = beat_dur * 4.0  # 1 bar per chord
        loop_duration = chord_dur * len(chords)
        total_frames = max(sample_rate, int(round(loop_duration * sample_rate)))
        two_pi = 2.0 * math.pi

        pcm = bytearray()
        for idx in range(total_frames):
            t = idx / float(sample_rate)
            bar_idx = int(t / chord_dur) % len(chords)
            chord = chords[bar_idx]
            t_in_bar = t % chord_dur

            # Soft cross-bar swell avoids clicks on loop or bar transitions
            bar_env = min(1.0, t_in_bar / 0.16) * min(1.0, (chord_dur - t_in_bar) / 0.18 + 0.4)
            bar_env = min(1.0, max(0.15, bar_env))

            val = 0.0
            for c_i, freq in enumerate(chord):
                val += 0.22 * math.sin(two_pi * freq * t + c_i * 0.4)
                val += (0.06 * bright) * math.sin(two_pi * (freq * 2.0) * t)
            val += 0.18 * math.sin(two_pi * (chord[0] * 0.5) * t)

            t_in_beat = t % beat_dur
            beat_num = int(t / beat_dur) % len(chord)
            pluck_env = math.exp(-t_in_beat * 7.0)
            val += pulse_w * pluck_env * math.sin(two_pi * chord[beat_num] * t)

            sample = int(max(-32000, min(32000, val * bar_env * 11500.0)))
            pcm.extend(struct.pack("<h", sample))

        with wave.open(str(dest_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(bytes(pcm))

    @staticmethod
    def mix_audio_tracks(
        *,
        ffmpeg_exe: str,
        narration_wav: Optional[Path],
        music_wav: Optional[Path],
        target_duration: float,
        dest_m4a: Path,
        music_volume: float = 0.16,
    ) -> None:
        """Mix voiceover narration and background music with auto-ducking & smooth fade-in/out to AAC."""
        if not narration_wav and not music_wav:
            return

        fade_out_start = max(0.0, round(target_duration - 1.5, 2))

        if narration_wav and music_wav:
            # Narration stays primary & loud; music sits subtly underneath (~16%) and ducks cleanly during speech
            fc = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"acompressor=threshold=-20dB:ratio=2.5:attack=15:release=180,volume=1.18[vo_main];"
                f"[vo_main]asplit=2[vo_mix][vo_sc];"
                f"[1:a]aresample=44100,aformat=channel_layouts=stereo,aloop=loop=-1:size=2e+09,"
                f"atrim=0:{target_duration:.3f},volume={music_volume:.2f},"
                f"afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_start}:d=1.4[bg_raw];"
                f"[bg_raw][vo_sc]sidechaincompress=threshold=0.018:ratio=4.5:attack=120:release=420[bg_ducked];"
                f"[vo_mix][bg_ducked]amix=inputs=2:duration=first:normalize=0,"
                f"alimiter=limit=0.95,atrim=0:{target_duration:.3f}[aout]"
            )
            cmd = [
                ffmpeg_exe, "-y",
                "-i", str(narration_wav),
                "-i", str(music_wav),
                "-filter_complex", fc,
                "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(dest_m4a),
            ]
        elif narration_wav:
            fc = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"acompressor=threshold=-20dB:ratio=2.5:attack=15:release=180,"
                f"volume=1.18,alimiter=limit=0.95,atrim=0:{target_duration:.3f}[aout]"
            )
            cmd = [
                ffmpeg_exe, "-y",
                "-i", str(narration_wav),
                "-filter_complex", fc,
                "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(dest_m4a),
            ]
        else:
            # Music-only track when user explicitly disabled voiceover
            fc = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,aloop=loop=-1:size=2e+09,"
                f"atrim=0:{target_duration:.3f},volume=0.52,"
                f"afade=t=in:st=0:d=0.8,afade=t=out:st={fade_out_start}:d=1.4[aout]"
            )
            cmd = [
                ffmpeg_exe, "-y",
                "-i", str(music_wav),
                "-filter_complex", fc,
                "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(dest_m4a),
            ]

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not dest_m4a.exists() or dest_m4a.stat().st_size < 100:
            raise RuntimeError(f"Audio mixing failed ({proc.returncode}): {proc.stderr[-300:]}")


background_music_engine = BackgroundMusicEngine()
