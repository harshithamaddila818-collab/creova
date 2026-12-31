import logging
import re
from typing import Optional

from core.config import config

logger = logging.getLogger(__name__)

NICHE_HASHTAG_POOLS = {
    "ai": [
        "#ArtificialIntelligence", "#AITools", "#MachineLearning", "#GenerativeAI",
        "#TechInnovation", "#PromptEngineering", "#FutureOfTech", "#Automation",
    ],
    "education": [
        "#StudyTips", "#StudentLife", "#EdTech", "#LearnWithAI",
        "#StudyMotivation", "#SmartLearning", "#CollegeLife", "#SelfImprovement",
    ],
    "creator": [
        "#ContentCreator", "#CreatorEconomy", "#SocialMediaGrowth", "#DigitalMarketing",
        "#PersonalBranding", "#ContentStrategy", "#ReelTips", "#GrowYourBrand",
    ],
    "coding": [
        "#SoftwareEngineering", "#BuildInPublic", "#CodingLife", "#TechCommunity",
        "#Developer", "#WebDevelopment", "#StartupLife", "#TechBuilder",
    ],
}


def strip_markdown(text: str) -> str:
    if not text:
        return ""
    cleaned = text.replace("**", "").replace("__", "").replace("`", "")
    cleaned = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", cleaned)
    return cleaned.strip()


def generate_reach_hashtags(topic: str, niche: str = "", platform: str = "instagram") -> list[str]:
    """Generate a 3-tier reach hashtag mix (broad discovery + mid-size community + topic-specific)."""
    blob = f"{topic} {niche}".lower()
    pool: list[str] = []

    if any(k in blob for k in ("ai", "llm", "gpt", "agent", "prompt", "machine", "bot")):
        pool.extend(NICHE_HASHTAG_POOLS["ai"])
    if any(k in blob for k in ("student", "learn", "study", "edu", "concept", "buddy", "exam", "school")):
        pool.extend(NICHE_HASHTAG_POOLS["education"])
    if any(k in blob for k in ("code", "dev", "build", "app", "hackathon", "software", "prototype")):
        pool.extend(NICHE_HASHTAG_POOLS["coding"])
    if not pool or any(k in blob for k in ("social", "content", "creator", "brand", "growth", "marketing")):
        pool.extend(NICHE_HASHTAG_POOLS["creator"])

    # Topic-specific camelCase tags from meaningful words
    words = [w for w in re.findall(r"[a-zA-Z0-9]{3,}", topic) if w.lower() not in {"day", "the", "and", "for", "with", "how", "why", "our", "from"}]
    specific: list[str] = []
    if len(words) >= 2:
        specific.append("#" + "".join(w.capitalize() for w in words[:3]))
    for w in words[:3]:
        specific.append(f"#{w.capitalize()}")

    combined: list[str] = []
    seen: set[str] = set()
    for tag in specific + pool:
        norm = tag.lower()
        if norm not in seen and len(tag) > 2:
            seen.add(norm)
            combined.append(tag)

    limit = 14 if platform == "instagram" else 5
    return combined[:limit]


def format_high_reach_caption(
    raw_text: str,
    *,
    platform: str = "instagram",
    niche: str = "",
    use_llm: bool = True,
) -> tuple[str, list[str]]:
    """Transform a raw note or topic into a clean, scroll-stopping, high-reach caption + hashtags."""
    clean = strip_markdown(raw_text)
    if not clean:
        clean = "Daily insight for builders and learners."

    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    title = lines[0][:90] if lines else clean[:90]
    hashtags = generate_reach_hashtags(clean, niche=niche, platform=platform)

    # If text already has substantial body + hashtags, just strip markdown and ensure hashtags exist
    existing_tags = re.findall(r"#\w+", clean)
    if len(clean) > 260 and len(existing_tags) >= (6 if platform == "instagram" else 3):
        return clean, existing_tags[:15]

    if use_llm and (config.GROQ_API_KEY or config.OPENAI_API_KEY or config.GEMINI_API_KEY):
        try:
            from lib.llm_client import llm_client

            if platform == "instagram":
                prompt = (
                    "Rewrite this raw post idea into a high-reach, engaging Instagram caption.\n"
                    "Rules:\n"
                    "- Line 1: Scroll-stopping hook (under 10 words) that makes people tap 'more'.\n"
                    "- Body: 3 short, punchy lines/takeaways with clean spacing.\n"
                    "- End with a Save/Share CTA (drives Instagram Explore reach).\n"
                    "- Follow with 12-15 targeted high-reach + niche hashtags (mix broad + specific).\n"
                    "- ZERO markdown asterisks (**), ZERO generic fluff.\n\n"
                    f"Raw post:\n{clean}"
                )
            else:
                prompt = (
                    "Rewrite this raw post idea into a high-engagement LinkedIn post.\n"
                    "Rules:\n"
                    "- Line 1: Strong professional hook.\n"
                    "- Body: Clear practitioner insight with 3 concise bullet points (•).\n"
                    "- End with an engaging peer question + 4-5 targeted professional hashtags.\n"
                    "- ZERO markdown asterisks (**).\n\n"
                    f"Raw post:\n{clean}"
                )
            generated = strip_markdown(llm_client.generate(prompt, temperature=0.65, max_tokens=700))
            if len(generated) > 80:
                found_tags = re.findall(r"#\w+", generated)
                if len(found_tags) < (5 if platform == "instagram" else 2):
                    generated = f"{generated}\n\n{' '.join(hashtags)}"
                    found_tags = hashtags
                return generated, found_tags[:15]
        except Exception as e:
            logger.debug(f"High-reach LLM caption fallback: {e}")

    body_text = "\n".join(lines[1:]) if len(lines) > 1 else clean
    if platform == "instagram":
        formatted = (
            f"{title}\n\n"
            f"{body_text}\n\n"
            "What makes this work in real life:\n"
            "• Keep the workflow simple enough to repeat every day\n"
            "• Focus on clarity first, speed second\n"
            "• Turn complex ideas into 1 actionable step\n\n"
            "Save this post for later and share it with someone who needs this today.\n\n"
            + " ".join(hashtags)
        )
    else:
        formatted = (
            f"{title}\n\n"
            f"{body_text}\n\n"
            "Key takeaways:\n"
            "• Clarity compounds faster than complexity\n"
            "• Structured prompts turn passive tools into active learning systems\n"
            "• Consistency comes from repeatable daily systems\n\n"
            "How are you applying this in your workflow right now?\n\n"
            + " ".join(hashtags)
        )
    return formatted, hashtags
