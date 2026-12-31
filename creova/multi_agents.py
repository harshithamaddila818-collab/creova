import hashlib
import json
import logging
import re
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

import requests

from core.config import config
from creova.caption_optimizer import generate_reach_hashtags, strip_markdown
from creova.media_generator import ai_media_generator
from creova.notifications import NotificationService
from creova.scheduler_utils import (
    compute_local_datetime_utc,
    compute_next_local_slot,
    get_zone,
    is_scheduled_day_match,
    parse_hhmm,
    to_local_label,
    to_utc_iso,
    utc_now,
)
from creova.store import CreovaStore

logger = logging.getLogger(__name__)


def _extract_json(raw: str) -> Optional[dict[str, Any]]:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except Exception:
        return None


def _llm_available() -> bool:
    prov = (config.LLM_PROVIDER or "").lower()
    if prov == "groq":
        return bool(config.GROQ_API_KEY)
    if prov == "gemini":
        return bool(config.GEMINI_API_KEY)
    if prov == "openai":
        return bool(config.OPENAI_API_KEY)
    if prov == "anthropic":
        return bool(config.ANTHROPIC_API_KEY)
    return False


class NicheUnderstandingAgent:
    """Builds and maintains a persistent user content profile & boundaries from onboarding preferences."""

    def analyze(self, prefs: dict[str, Any]) -> dict[str, Any]:
        niche = (prefs.get("niche") or "Creator Productivity & Technology").strip()
        desc = (prefs.get("account_description") or "").strip()
        audience = (prefs.get("target_audience") or "Creators, students, and builders").strip()
        tone = (prefs.get("style_tone") or "Clear, practical, and authentic").strip()
        lang = (prefs.get("content_language") or "English").strip()

        if _llm_available():
            try:
                from lib.llm_client import llm_client

                prompt = (
                    "You are CREOVA's Niche Understanding Agent.\n"
                    "Build a structured JSON content profile from these user settings:\n"
                    f"Niche: {niche}\nDescription: {desc}\nAudience: {audience}\nTone: {tone}\nLanguage: {lang}\n\n"
                    "Return ONLY valid JSON with keys:\n"
                    '{"pillars": ["..."], "core_themes": ["..."], "audience_pain_points": ["..."], '
                    '"boundaries": ["..."], "voice_summary": "..."}'
                )
                parsed = _extract_json(llm_client.generate(prompt, temperature=0.3, max_tokens=700))
                if parsed and parsed.get("pillars"):
                    return parsed
            except Exception as e:
                logger.warning(f"NicheUnderstandingAgent LLM fallback: {e}")

        return {
            "pillars": [
                f"{niche} Foundations & How-To Guides",
                f"Real-World {niche} Workflows & Case Studies",
                f"Common Mistakes & Practical Fixes in {niche}",
                f"Tools, Frameworks & Trends Shaping {niche}",
            ],
            "core_themes": [niche, audience, "Actionable Systems", "Consistent Execution"],
            "audience_pain_points": [
                f"Lack of clear, practical {niche} workflows",
                "Information overload without step-by-step execution",
                "Maintaining consistency across Instagram and LinkedIn",
            ],
            "boundaries": [
                "No fabricated metrics or secret algorithm claims",
                "No generic clickbait unrelated to user niche",
                "Stay aligned with user tone and language preferences",
            ],
            "voice_summary": f"{tone} voice tailored for {audience} in {lang}.",
        }


class TrendIntelligenceAgent:
    """Researches permitted trend feeds filtered strictly by user niche and relevance."""

    PERMITTED_FEEDS = [
        ("HackerNews", "https://hnrss.org/frontpage?count=12"),
        ("ArXiv AI", "http://export.arxiv.org/rss/cs.AI"),
    ]

    def discover_trends(self, prefs: dict[str, Any], limit: int = 5) -> list[dict[str, str]]:
        niche = (prefs.get("niche") or "AI & Creator Economy").strip()
        keywords = [w.lower() for w in re.findall(r"[a-zA-Z0-9]{3,}", niche)]
        candidates: list[dict[str, str]] = []

        for source_name, feed_url in self.PERMITTED_FEEDS:
            try:
                entries: list[dict[str, str]] = []
                try:
                    import feedparser

                    parsed = feedparser.parse(feed_url)
                    for e in (parsed.entries or [])[:8]:
                        entries.append({
                            "title": str(getattr(e, "title", "") or "").strip(),
                            "summary": str(getattr(e, "summary", "") or ""),
                            "url": str(getattr(e, "link", "") or "").strip(),
                        })
                except ImportError:
                    resp = requests.get(feed_url, timeout=5)
                    if resp.status_code == 200:
                        root = ET.fromstring(resp.text)
                        for item in root.findall(".//item")[:8]:
                            entries.append({
                                "title": (item.findtext("title") or "").strip(),
                                "summary": (item.findtext("description") or "").strip(),
                                "url": (item.findtext("link") or "").strip(),
                            })

                for entry in entries:
                    title = entry["title"]
                    summary = re.sub(r"<[^>]+>", "", entry["summary"]).strip()[:280]
                    link = entry["url"]
                    if not title:
                        continue
                    text_blob = f"{title} {summary}".lower()
                    score = sum(1 for kw in keywords if kw in text_blob)
                    candidates.append({
                        "source": source_name,
                        "title": title,
                        "summary": summary or title,
                        "url": link,
                        "relevance_score": str(score),
                    })
            except Exception as e:
                logger.debug(f"Trend feed {source_name} skipped: {e}")

        # Sort by keyword relevance first; keep niche-grounded fallback topics if live feeds are empty/offline
        candidates.sort(key=lambda c: int(c.get("relevance_score", "0")), reverse=True)
        relevant = [c for c in candidates if int(c.get("relevance_score", "0")) > 0]
        if relevant:
            return relevant[:limit]

        # Niche-specific curated synthesis when feeds don't match niche keywords or network is offline
        return [
            {
                "source": "CREOVA Niche Intelligence",
                "title": f"Practical {niche} systems that save 5+ hours a week",
                "summary": f"Breaking down repeatable {niche} workflows for {prefs.get('target_audience') or 'modern builders'}.",
                "url": "",
                "relevance_score": "3",
            },
            {
                "source": "CREOVA Niche Intelligence",
                "title": f"3 overlooked fundamentals in {niche} right now",
                "summary": f"What separates consistent execution from hype in {niche}.",
                "url": "",
                "relevance_score": "2",
            },
            {
                "source": "CREOVA Niche Intelligence",
                "title": f"Behind the workflow: turning {niche} ideas into daily output",
                "summary": f"A transparent look at planning, testing, and refining {niche} work.",
                "url": "",
                "relevance_score": "2",
            },
        ]


class ContentPlanningAgent:
    """Creates daily/weekly content plans while preventing repetitive topics and ensuring format variety."""

    def plan_for_date(
        self,
        *,
        user_id: int,
        plan_date_local: str,
        prefs: dict[str, Any],
        trends: list[dict[str, str]],
        recent_topics: list[str],
        platforms: list[str],
        optimization_hints: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        profile = prefs.get("niche_profile_json") or {}
        pillars = profile.get("pillars") or [f"{prefs.get('niche', 'Niche')} Insights"]
        formats = prefs.get("content_formats") or ["text", "image", "carousel", "reel"]
        recent_lower = {t.lower().strip() for t in recent_topics}

        day_idx = sum(ord(c) for c in plan_date_local)
        plans: list[dict[str, Any]] = []

        for idx, plat in enumerate(platforms):
            pillar = pillars[(day_idx + idx) % len(pillars)]
            chosen_trend = None
            for tr in trends:
                if tr["title"].lower().strip() not in recent_lower:
                    chosen_trend = tr
                    recent_lower.add(tr["title"].lower().strip())
                    break
            if not chosen_trend:
                chosen_trend = {
                    "title": f"{pillar} — {plan_date_local} Edition",
                    "summary": prefs.get("account_description") or prefs.get("niche") or "Daily audience insight",
                    "source": "Content Calendar Rotation",
                }

            if plat == "instagram":
                allowed_ig = [f for f in formats if f in ("reel", "video", "carousel", "image")] or ["image"]
                if optimization_hints and optimization_hints.get("top_ig_format") in allowed_ig and "reel" not in allowed_ig:
                    fmt = optimization_hints["top_ig_format"]
                else:
                    fmt = allowed_ig[(day_idx + idx) % len(allowed_ig)]
            else:
                allowed_li = [f for f in formats if f in ("text", "carousel", "image", "reel", "video")] or ["text"]
                fmt = allowed_li[(day_idx + idx) % len(allowed_li)]

            plans.append({
                "user_id": user_id,
                "plan_date_local": plan_date_local,
                "platform": plat,
                "pillar": pillar,
                "topic": chosen_trend["title"],
                "angle": chosen_trend.get("summary", ""),
                "content_format": fmt,
                "trend_source": chosen_trend.get("source", ""),
            })
        return plans


@dataclass
class PlatformDraft:
    platform: str
    content_format: str
    title: str
    hook: str
    caption: str
    hashtags: list[str] = field(default_factory=list)
    reel_script: str = ""
    carousel_slides: list[str] = field(default_factory=list)
    visual_suggestion: str = ""
    cta: str = ""


class InstagramStrategyAgent:
    """Generates Instagram-native hooks, Reel scripts, carousel concepts, captions, hashtags & visual cues."""

    def generate(self, plan: dict[str, Any], prefs: dict[str, Any]) -> PlatformDraft:
        niche = prefs.get("niche") or "Creators"
        audience = prefs.get("target_audience") or "builders and creators"
        tone = prefs.get("style_tone") or "engaging and practical"
        lang = prefs.get("content_language") or "English"
        topic = plan["topic"]
        angle = plan.get("angle") or topic
        fmt = plan.get("content_format") or "carousel"

        if _llm_available():
            try:
                from lib.llm_client import llm_client

                prompt = (
                    "You are CREOVA's Instagram Strategy Agent.\n"
                    f"Language: {lang}. Tone: {tone}. Niche: {niche}. Audience: {audience}.\n"
                    f"Format: {fmt}. Topic: {topic}. Context: {angle}\n\n"
                    "Return ONLY valid JSON with keys:\n"
                    '{"title": "...", "hook": "...", "caption": "...", "hashtags": ["#tag1", ...], '
                    '"reel_script": "...", "carousel_slides": ["Slide 1: ...", "Slide 2: ...", ...], '
                    '"visual_suggestion": "...", "cta": "..."}\n'
                    "Rules: ZERO markdown asterisks (**). Line 1 must be a sharp, specific scroll-stopping hook (under 10 words). "
                    "Include a real concrete example, mini prompt, or specific step-by-step workflow (NO generic clichés like 'unlock your potential' or 'most creators lose hours'). "
                    "End with a save/share CTA and 12-15 high-reach discovery + niche hashtags. Never guarantee viral reach."
                )
                parsed = _extract_json(llm_client.generate(prompt, temperature=0.6, max_tokens=1100))
                if parsed and parsed.get("caption"):
                    cap = strip_markdown(str(parsed["caption"]))
                    tags = [str(h) for h in (parsed.get("hashtags") or []) if str(h).strip()]
                    if len(tags) < 8:
                        tags = generate_reach_hashtags(topic, niche=niche, platform="instagram")
                    if cap.count("#") < 6:
                        cap = f"{cap}\n\n{' '.join(tags[:14])}"
                    return PlatformDraft(
                        platform="instagram",
                        content_format=fmt,
                        title=strip_markdown(str(parsed.get("title") or topic))[:80],
                        hook=strip_markdown(str(parsed.get("hook") or "")),
                        caption=cap,
                        hashtags=tags[:15],
                        reel_script=strip_markdown(str(parsed.get("reel_script") or "")),
                        carousel_slides=[strip_markdown(str(s)) for s in (parsed.get("carousel_slides") or [])[:7]],
                        visual_suggestion=strip_markdown(str(parsed.get("visual_suggestion") or "")),
                        cta=strip_markdown(str(parsed.get("cta") or "")),
                    )
            except Exception as e:
                logger.warning(f"InstagramStrategyAgent LLM fallback: {e}")

        hashtags = generate_reach_hashtags(topic, niche=niche, platform="instagram")
        hook = f"Stop guessing your daily {niche} workflow."
        cta = "Save this post for your next workflow session and share it with someone who needs it."
        caption = (
            f"{hook}\n\n"
            f"{strip_markdown(topic)}\n\n"
            f"For {audience}, consistency beats intensity:\n"
            "1. Pick one clear problem your audience asked about this week.\n"
            "2. Show the exact 3-step breakdown instead of vague advice.\n"
            f"3. Keep your {fmt} visual clean and scannable in under 5 seconds.\n\n"
            f"{cta}\n\n"
            + " ".join(hashtags)
        )
        reel_script = (
            f"[0-3s Hook] {hook}\n"
            f"[3-20s Value] Here is a quick breakdown of {topic}: start with the core bottleneck, show one concrete example, and finish with a repeatable takeaway.\n"
            f"[20-30s CTA] {cta}"
        )
        slides = [
            f"Slide 1 (Cover): {topic[:55]}",
            f"Slide 2 (The Problem): Why most {audience} struggle here",
            "Slide 3 (Step 1): Clarify the core input & goal",
            "Slide 4 (Step 2): Apply a repeatable framework",
            f"Slide 5 (Takeaway & CTA): {cta}",
        ]
        return PlatformDraft(
            platform="instagram",
            content_format=fmt,
            title=topic[:80],
            hook=hook,
            caption=caption,
            hashtags=hashtags,
            reel_script=reel_script,
            carousel_slides=slides,
            visual_suggestion=f"Clean high-contrast vertical card or 25s talking-head Reel illustrating '{topic[:50]}' with bold step labels.",
            cta=cta,
        )


class LinkedInStrategyAgent:
    """Generates LinkedIn-native professional posts, stories, and industry insights (distinct from Instagram)."""

    def generate(self, plan: dict[str, Any], prefs: dict[str, Any]) -> PlatformDraft:
        niche = prefs.get("niche") or "Technology & Growth"
        audience = prefs.get("target_audience") or "professionals and founders"
        tone = prefs.get("style_tone") or "thoughtful, credible, and practitioner-led"
        lang = prefs.get("content_language") or "English"
        topic = plan["topic"]
        angle = plan.get("angle") or topic
        pillar = plan.get("pillar") or niche

        if _llm_available():
            try:
                from lib.llm_client import llm_client

                prompt = (
                    "You are CREOVA's LinkedIn Strategy Agent.\n"
                    f"Language: {lang}. Tone: {tone}. Niche: {niche}. Audience: {audience}.\n"
                    f"Content Pillar: {pillar}. Topic: {topic}. Context: {angle}\n\n"
                    "Return ONLY valid JSON with keys:\n"
                    '{"title": "...", "hook": "...", "caption": "...", "hashtags": ["#tag1", ...], '
                    '"visual_suggestion": "...", "cta": "..."}\n'
                    "Rules: Write a genuinely sharp, non-generic LinkedIn post (600-1200 chars), completely distinct from Instagram style. "
                    "Lead with a contrarian or specific practitioner observation, include concrete tools/prompt patterns/real numbers or lessons (BAN generic filler like 'most creators lose hours' or 'consistency beats intensity'), "
                    "use • bullet points, ZERO markdown asterisks (**), and 4-5 targeted professional hashtags."
                )
                parsed = _extract_json(llm_client.generate(prompt, temperature=0.55, max_tokens=1050))
                if parsed and parsed.get("caption"):
                    cap = strip_markdown(str(parsed["caption"]))
                    tags = [str(h) for h in (parsed.get("hashtags") or []) if str(h).strip()]
                    if len(tags) < 3:
                        tags = generate_reach_hashtags(topic, niche=niche, platform="linkedin")
                    if cap.count("#") < 2:
                        cap = f"{cap}\n\n{' '.join(tags[:5])}"
                    return PlatformDraft(
                        platform="linkedin",
                        content_format=plan.get("content_format") or "text",
                        title=strip_markdown(str(parsed.get("title") or topic))[:80],
                        hook=strip_markdown(str(parsed.get("hook") or "")),
                        caption=cap,
                        hashtags=tags[:5],
                        visual_suggestion=strip_markdown(str(parsed.get("visual_suggestion") or "")),
                        cta=strip_markdown(str(parsed.get("cta") or "")),
                    )
            except Exception as e:
                logger.warning(f"LinkedInStrategyAgent LLM fallback: {e}")

        clean_tag = re.sub(r"[^a-zA-Z0-9]", "", niche.split()[0] if niche.split() else "Strategy")
        hashtags = [f"#{clean_tag}", "#Leadership", "#SystemsThinking", "#ProfessionalGrowth"]
        hook = f"Most teams overcomplicate {topic[:65]} — here is a clearer way to structure it."
        cta = "How are you approaching this in your work right now?"
        caption = (
            f"{hook}\n\n"
            f"When working in {niche}, the real leverage rarely comes from chasing every new trend. "
            f"It comes from translating core insights into decisions {audience} can actually use.\n\n"
            "Three principles that hold up in practice:\n"
            f"• Anchor every piece of work around a real problem in {pillar}\n"
            "• Measure what improved clarity or execution, not vanity noise\n"
            "• Build repeatable workflows so quality stays high on busy weeks\n\n"
            f"{cta}\n\n"
            + " ".join(hashtags)
        )
        return PlatformDraft(
            platform="linkedin",
            content_format=plan.get("content_format") or "text",
            title=topic[:80],
            hook=hook,
            caption=caption,
            hashtags=hashtags,
            visual_suggestion=f"Clean minimalist architecture/framework diagram summarizing '{topic[:45]}' on a light canvas.",
            cta=cta,
        )


class ContentQualityAgent:
    """Validates relevance, formatting, media compatibility, misleading claims, and duplicate protection."""

    MISLEADING_PATTERNS = [
        r"\bguaranteed\s+viral\b",
        r"\bsecret\s+algorithm\b",
        r"\b100%\s+guaranteed\b",
        r"\binstant\s+millions\b",
    ]

    def validate(
        self,
        *,
        draft: PlatformDraft,
        prefs: dict[str, Any],
        recent_hashes: set[str],
        media_path: str = "",
        media_url: str = "",
    ) -> dict[str, Any]:
        notes: list[str] = []
        score = 95

        caption = (draft.caption or "").strip()
        if len(caption) < 40:
            score -= 25
            notes.append("Caption is very short; expand with clearer context.")

        if "**" in caption:
            draft.caption = caption.replace("**", "")
            notes.append("Stripped raw markdown asterisks for native platform rendering.")
            score -= 3

        for pat in self.MISLEADING_PATTERNS:
            if re.search(pat, caption, re.IGNORECASE):
                score -= 20
                notes.append("Flagged potentially misleading/overpromised claim; softened wording recommended.")

        content_hash = hashlib.sha256(draft.caption.strip().encode("utf-8")).hexdigest()
        if content_hash in recent_hashes:
            score -= 30
            notes.append("Duplicate content hash detected compared to recent posts.")

        if draft.platform == "instagram" and not (media_path or media_url):
            notes.append("Instagram requires an image or video before live API dispatch (attach media or use Sandbox preview).")
            score -= 5

        if not draft.hashtags:
            notes.append("Consider adding 3-5 relevant hashtags for discoverability.")
            score -= 5

        if not notes:
            notes.append("Passed relevance, formatting, originality, and safety checks.")

        return {
            "passed": score >= 60,
            "quality_score": max(0, min(100, score)),
            "quality_notes": notes,
            "content_hash": content_hash,
        }


class ApprovalAgent:
    """Handles Mode A approval request creation, approve/edit/reject decisions, and deadline fallback."""

    def __init__(self, store: CreovaStore, notifier: NotificationService):
        self.store = store
        self.notifier = notifier

    def request_approval(
        self,
        *,
        user_id: int,
        item: dict[str, Any],
        post_id: Optional[int],
        settings: dict[str, Any],
        date_key: str,
    ) -> dict[str, Any]:
        idem_key = f"approval-req-u{user_id}-{item['platform']}-{date_key}-item{item['id']}"
        approval_id = self.store.create_approval_request(
            user_id=user_id,
            post_id=post_id,
            item_id=item["id"],
            platform=item["platform"],
            planned_publish_utc=item.get("scheduled_for_utc"),
            planned_publish_local=item.get("scheduled_for_ist"),
            approval_deadline_utc=item.get("approval_deadline_utc") or item.get("scheduled_for_utc"),
            notification_idempotency_key=idem_key,
        )
        delivery = self.notifier.send_approval_notification(
            user_id=user_id,
            item=item,
            settings=settings,
            idempotency_key=f"notif-{idem_key}",
        )
        return {"approval_request_id": approval_id, "notification_delivery": delivery}

    def process_expired_deadlines(self, now_utc_iso: str) -> list[dict[str, Any]]:
        """Enforce Mode A fallback rule (skip or reschedule) for unapproved posts past their deadline."""
        expired = self.store.get_expired_pending_items(now_utc_iso)
        actions: list[dict[str, Any]] = []
        for item in expired:
            user_id = item.get("user_id") or 1
            settings = self.store.get_automation_settings(user_id) or {}
            fallback = item.get("fallback_rule") or settings.get("fallback_rule") or "skip"
            tz_name = item.get("timezone") or settings.get("timezone") or "Asia/Kolkata"

            if fallback == "reschedule":
                hhmm = (
                    settings.get("ig_publish_time_local", "09:00")
                    if item["platform"] == "instagram"
                    else settings.get("li_publish_time_local", "11:00")
                )
                ref = utc_now() + timedelta(days=1)
                next_utc, next_label = compute_next_local_slot(
                    publish_time_local=hhmm,
                    tz_name=tz_name,
                    frequency="daily",
                    now_utc=ref,
                )
                self.store.update_item(
                    item["id"],
                    scheduled_for_utc=next_utc,
                    scheduled_for_ist=next_label,
                    approval_deadline_utc=next_utc,
                    last_error="Unapproved before deadline; auto-rescheduled to next slot.",
                )
                self.store.decide_approval_by_item(
                    item["id"], "expired_rescheduled", decision_by="system", decision_note=f"Rescheduled to {next_label}"
                )
                self.store.add_log(
                    "ApprovalAgent",
                    f"Item #{item['id']} unapproved before deadline; rescheduled to {next_label}.",
                    level="warning",
                    item_id=item["id"],
                )
                actions.append({"item_id": item["id"], "action": "rescheduled", "next_slot": next_label})
            else:
                self.store.skip_item(item["id"], reason="Approval deadline passed (fallback: skip).")
                self.store.add_log(
                    "ApprovalAgent",
                    f"Item #{item['id']} skipped because approval deadline passed without approval.",
                    level="warning",
                    item_id=item["id"],
                )
                actions.append({"item_id": item["id"], "action": "skipped"})
        return actions


class AnalyticsAgent:
    """Collects and summarizes platform metrics & delivery health."""

    def __init__(self, store: CreovaStore):
        self.store = store

    def record_post_dispatch_metrics(self, user_id: int, item: dict[str, Any], delivery_mode: str):
        """Record initial analytics record when a post publishes (clearly marked source)."""
        today = datetime.now(get_zone(item.get("timezone") or "Asia/Kolkata")).strftime("%Y-%m-%d")
        if delivery_mode == "sandbox_demo":
            # Clearly tagged as sandbox_estimate — never misrepresented as live platform telemetry
            self.store.record_analytics(
                user_id=user_id,
                item_id=item["id"],
                platform=item["platform"],
                metric_date=today,
                impressions=0,
                reach=0,
                likes=0,
                comments=0,
                shares=0,
                saves=0,
                clicks=0,
                source="sandbox_demo",
            )
        else:
            # Live API post starts at 0 until platform insights webhook/poll syncs real numbers
            self.store.record_analytics(
                user_id=user_id,
                item_id=item["id"],
                platform=item["platform"],
                metric_date=today,
                source="platform_api",
            )

    def summarize(self, user_id: Optional[int] = None) -> dict[str, Any]:
        rows = self.store.list_analytics(user_id=user_id, limit=200)
        by_platform: dict[str, dict[str, Any]] = {}
        for r in rows:
            p = r["platform"]
            bucket = by_platform.setdefault(
                p, {"posts": 0, "impressions": 0, "reach": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0}
            )
            bucket["posts"] += 1
            for k in ("impressions", "reach", "likes", "comments", "shares", "saves"):
                bucket[k] += int(r.get(k) or 0)
        return {"records_count": len(rows), "by_platform": by_platform, "recent": rows[:20]}


class OptimizationAgent:
    """Analyzes historical performance & queue outcomes to guide future planning without violating user preferences."""

    def __init__(self, store: CreovaStore):
        self.store = store

    def generate_recommendations(self, user_id: int = 1) -> dict[str, Any]:
        items = self.store.list_items(limit=300)
        prefs = self.store.get_preferences(user_id) or {}
        settings = self.store.get_automation_settings(user_id) or {}
        analytics_rows = self.store.list_analytics(user_id=user_id, limit=100)

        recs: list[str] = []
        ig_items = [i for i in items if i["platform"] == "instagram"]
        li_items = [i for i in items if i["platform"] == "linkedin"]
        rejected = [i for i in items if i.get("approval_status") == "rejected"]
        skipped = [i for i in items if i.get("publish_status") == "skipped"]

        if rejected:
            recs.append(
                f"{len(rejected)} draft(s) were rejected recently — tighten Niche Boundaries or tone in Automation Settings to improve first-pass alignment."
            )
        if skipped:
            recs.append(
                f"{len(skipped)} post(s) missed the approval window — consider moving approval time earlier or widening your minimum review window."
            )
        if prefs.get("niche") and not ig_items and "instagram" in (prefs.get("platforms") or []):
            recs.append("Instagram is enabled in your strategy, but no Instagram drafts are queued yet. Run the Daily AI Workflow to generate one.")
        if prefs.get("niche") and not li_items and "linkedin" in (prefs.get("platforms") or []):
            recs.append("LinkedIn is enabled in your strategy, but no LinkedIn posts are queued yet.")

        top_ig_format = "carousel"
        if analytics_rows:
            avg_eng = round(sum(float(r.get("engagement_rate") or 0) for r in analytics_rows) / len(analytics_rows), 2)
            if avg_eng > 0:
                recs.append(f"Average recorded engagement rate across synced metrics is {avg_eng}%. Keep prioritizing high-clarity hooks.")

        if not recs:
            recs.append(
                f"Strategy is aligned with your '{prefs.get('niche') or 'creator'}' niche ({settings.get('automation_mode', 'approval_required').replace('_', ' ')} mode)."
            )

        return {
            "recommendations": recs,
            "hints": {"top_ig_format": top_ig_format},
        }


class MasterOrchestratorAgent:
    """Controls the full autonomous workflow:
    User Profile -> Niche Understanding -> Trend Research -> Content Planning ->
    Platform-Specific Generation -> Quality Validation -> Approval Decision ->
    Publishing Queue -> Scheduler -> Platform API -> Analytics -> Strategy Optimization.
    """

    def __init__(self, store: CreovaStore, publisher, notifier: NotificationService):
        self.store = store
        self.publisher = publisher
        self.notifier = notifier
        self.niche_agent = NicheUnderstandingAgent()
        self.trend_agent = TrendIntelligenceAgent()
        self.planner_agent = ContentPlanningAgent()
        self.ig_agent = InstagramStrategyAgent()
        self.li_agent = LinkedInStrategyAgent()
        self.quality_agent = ContentQualityAgent()
        self.approval_agent = ApprovalAgent(store, notifier)
        self.analytics_agent = AnalyticsAgent(store)
        self.optimization_agent = OptimizationAgent(store)

    def _log_stage(self, user_id: int, run_id: str, agent: str, stage: str, summary: str, t0: float, status: str = "completed", details: Optional[dict] = None):
        ms = int((time.perf_counter() - t0) * 1000)
        self.store.add_agent_execution_log(
            user_id=user_id,
            workflow_run_id=run_id,
            agent_name=agent,
            stage=stage,
            status=status,
            summary=summary,
            details=details or {},
            duration_ms=ms,
        )
        self.store.add_log(agent, summary, level="info" if status == "completed" else "warning")

    def run_daily_workflow(
        self,
        *,
        user_id: int = 1,
        target_date_local: Optional[str] = None,
        force: bool = False,
    ) -> dict[str, Any]:
        run_id = uuid.uuid4().hex[:10]
        prefs = self.store.get_preferences(user_id)
        settings = self.store.get_automation_settings(user_id)

        if not prefs or not prefs.get("niche"):
            raise ValueError("Complete Initial Automation Setup (niche & strategy) before running the AI workflow.")
        if not settings:
            raise ValueError("Automation settings are not configured yet.")

        if not force and settings.get("automation_status") != "active":
            return {"skipped": True, "reason": f"Automation is currently {settings.get('automation_status')}."}

        tz_name = settings.get("timezone") or "Asia/Kolkata"
        tz = get_zone(tz_name)
        now_local = utc_now().astimezone(tz)
        if target_date_local:
            plan_date = datetime.strptime(target_date_local.strip(), "%Y-%m-%d").date()
        else:
            plan_date = now_local.date()
        plan_date_str = plan_date.strftime("%Y-%m-%d")

        if not force and settings.get("last_planned_date_local") == plan_date_str:
            return {"skipped": True, "reason": f"Workflow already ran for {plan_date_str}."}

        if not force and not is_scheduled_day_match(
            plan_date,
            frequency=settings.get("frequency", "daily"),
            days_of_week=settings.get("days_of_week") or [],
            custom_dates=settings.get("custom_dates") or [],
        ):
            return {"skipped": True, "reason": f"{plan_date_str} is not a scheduled publishing day."}

        mode = settings.get("automation_mode", "approval_required")
        if mode == "fully_automatic" and not settings.get("auto_publish_authorized"):
            raise ValueError("Fully automatic mode requires explicit user authorization.")

        # 1. Niche Understanding
        t0 = time.perf_counter()
        profile = prefs.get("niche_profile_json") or {}
        if not profile.get("pillars"):
            profile = self.niche_agent.analyze(prefs)
            prefs = self.store.upsert_preferences(user_id, {"niche_profile_json": profile})
        self._log_stage(user_id, run_id, "NicheUnderstandingAgent", "niche", f"Loaded niche profile for '{prefs['niche']}'.", t0)

        # 2. Trend Intelligence
        t0 = time.perf_counter()
        trends = self.trend_agent.discover_trends(prefs)
        self._log_stage(user_id, run_id, "TrendIntelligenceAgent", "trends", f"Identified {len(trends)} niche-relevant topic candidate(s).", t0)

        # 3. Optimization hints & Content Planning
        t0 = time.perf_counter()
        opt = self.optimization_agent.generate_recommendations(user_id)
        recent_cal = self.store.list_calendar_entries(user_id=user_id, limit=20)
        recent_topics = [c["topic"] for c in recent_cal]
        platforms = [p for p in (prefs.get("platforms") or ["instagram", "linkedin"]) if p in ("instagram", "linkedin")]
        if not platforms:
            platforms = ["instagram", "linkedin"]

        plans = self.planner_agent.plan_for_date(
            user_id=user_id,
            plan_date_local=plan_date_str,
            prefs=prefs,
            trends=trends,
            recent_topics=recent_topics,
            platforms=platforms,
            optimization_hints=opt.get("hints"),
        )
        self._log_stage(user_id, run_id, "ContentPlanningAgent", "plan", f"Planned {len(plans)} platform-specific slot(s) for {plan_date_str}.", t0)

        # 4-7. Platform Generation -> Quality Validation -> Approval / Queue
        recent_hashes = self.store.find_recent_content_hashes(user_id=user_id)
        created_items: list[dict[str, Any]] = []
        approval_results: list[dict[str, Any]] = []

        for plan in plans:
            plat = plan["platform"]
            cal_id = self.store.add_calendar_entry(
                user_id=user_id,
                plan_date_local=plan_date_str,
                platform=plat,
                pillar=plan["pillar"],
                topic=plan["topic"],
                angle=plan["angle"],
                content_format=plan["content_format"],
                trend_source=plan["trend_source"],
            )

            t_gen = time.perf_counter()
            if plat == "instagram":
                draft = self.ig_agent.generate(plan, prefs)
                hhmm = settings.get("ig_publish_time_local", "09:00")
            else:
                draft = self.li_agent.generate(plan, prefs)
                hhmm = settings.get("li_publish_time_local", "11:00")
            self._log_stage(
                user_id, run_id,
                "InstagramStrategyAgent" if plat == "instagram" else "LinkedInStrategyAgent",
                "generate",
                f"Generated {plat} {draft.content_format} draft: '{draft.title}'.",
                t_gen,
            )

            # Generate AI video/Reel when format is reel/video, otherwise generate AI image
            t_media = time.perf_counter()
            if draft.content_format in ("reel", "video"):
                gen_media = ai_media_generator.generate_video_for_post(
                    title=draft.title,
                    caption=draft.caption,
                    reel_script=draft.reel_script,
                    platform=plat,
                    pillar=plan["pillar"],
                    visual_suggestion=draft.visual_suggestion,
                    language=prefs.get("content_language") or "en",
                )
            else:
                gen_media = ai_media_generator.generate_for_post(
                    title=draft.title,
                    caption=draft.caption,
                    platform=plat,
                    pillar=plan["pillar"],
                    visual_suggestion=draft.visual_suggestion,
                    hashtags=draft.hashtags,
                )
            self._log_stage(
                user_id, run_id, "MediaAgent", "media_generate",
                f"Generated {gen_media['media_type']} ({gen_media['width']}x{gen_media['height']}, {gen_media['generator_source']}) for {plat}.",
                t_media,
            )

            t_qual = time.perf_counter()
            qc = self.quality_agent.validate(
                draft=draft,
                prefs=prefs,
                recent_hashes=recent_hashes,
                media_path=gen_media["media_path"],
                media_url=gen_media["media_url"],
            )
            recent_hashes.add(qc["content_hash"])
            self._log_stage(
                user_id, run_id, "ContentQualityAgent", "quality",
                f"Validated {plat} draft (score={qc['quality_score']}/100).", t_qual,
                details=qc,
            )

            # Determine scheduled slot in user's local timezone; if today's slot already passed, schedule next valid slot
            pub_utc_iso, pub_local_label = compute_local_datetime_utc(plan_date, hhmm, tz_name)
            if plan_date >= now_local.date() and pub_utc_iso <= to_utc_iso(utc_now()):
                pub_utc_iso, pub_local_label = compute_next_local_slot(hhmm, tz_name=tz_name, frequency="daily")

            approval_status = "approved" if mode == "fully_automatic" else "pending_approval"
            publish_status = "scheduled" if mode == "fully_automatic" else "pending_approval"

            item_id = self.store.create_item(
                user_id=user_id,
                mode="ai_automation",
                title=draft.title,
                platform=plat,
                media_type=gen_media["media_type"],
                raw_input=plan["topic"],
                caption=draft.caption,
                instagram_version=draft.caption if plat == "instagram" else "",
                linkedin_version=draft.caption if plat == "linkedin" else "",
                hashtags=draft.hashtags,
                reel_script=draft.reel_script,
                carousel_slides=draft.carousel_slides,
                visual_suggestion=draft.visual_suggestion,
                cta=draft.cta,
                media_path=gen_media["media_path"],
                media_url=gen_media["media_url"],
                approval_status=approval_status,
                publish_status=publish_status,
                scheduled_for_utc=pub_utc_iso,
                scheduled_for_ist=pub_local_label,
                timezone_name=tz_name,
                approval_deadline_utc=pub_utc_iso,
                fallback_rule=settings.get("fallback_rule", "skip"),
                quality_score=qc["quality_score"],
                quality_notes=qc["quality_notes"],
                pillar=plan["pillar"],
            )
            post_id = self.store.create_generated_post(
                user_id=user_id,
                calendar_id=cal_id,
                item_id=item_id,
                platform=plat,
                content_format=draft.content_format,
                title=draft.title,
                hook=draft.hook,
                caption=draft.caption,
                hashtags=draft.hashtags,
                reel_script=draft.reel_script,
                carousel_slides=draft.carousel_slides,
                visual_suggestion=draft.visual_suggestion,
                cta=draft.cta,
                quality_score=qc["quality_score"],
                quality_notes=qc["quality_notes"],
                content_hash=qc["content_hash"],
                approval_status=approval_status,
                publish_status=publish_status,
                scheduled_for_utc=pub_utc_iso,
                scheduled_for_local=pub_local_label,
                timezone=tz_name,
            )
            gen_mime = gen_media.get("mime_type") or (
                "video/mp4"
                if str(gen_media.get("media_url", "")).lower().endswith(".mp4")
                or gen_media.get("media_type") in ("video", "reel")
                else "image/jpeg"
            )
            self.store.save_post_media(
                user_id=user_id,
                post_id=post_id,
                item_id=item_id,
                media_type=gen_media["media_type"],
                filename=gen_media["filename"],
                storage_path=gen_media["media_path"],
                public_url=gen_media["media_url"],
                mime_type=gen_mime,
                size_bytes=gen_media["size_bytes"],
            )
            item = self.store.get_item(item_id)
            created_items.append(item)

            if mode == "approval_required":
                t_app = time.perf_counter()
                app_res = self.approval_agent.request_approval(
                    user_id=user_id,
                    item=item,
                    post_id=post_id,
                    settings=settings,
                    date_key=plan_date_str,
                )
                approval_results.append(app_res)
                self._log_stage(
                    user_id, run_id, "ApprovalAgent", "approval_notify",
                    f"Sent {plat} approval notification for {pub_local_label}.",
                    t_app,
                    details=app_res,
                )

        self.store.upsert_automation_settings(user_id, {"last_planned_date_local": plan_date_str})
        return {
            "workflow_run_id": run_id,
            "plan_date_local": plan_date_str,
            "automation_mode": mode,
            "items": created_items,
            "approvals": approval_results,
            "recommendations": opt["recommendations"],
        }

    def check_scheduled_approval_triggers(self) -> list[dict[str, Any]]:
        """Called by the monitor tick: triggers Mode A / Mode B daily generation when user's configured time arrives."""
        triggered: list[dict[str, Any]] = []
        now_utc = utc_now()

        for settings in self.store.list_all_automation_settings():
            if settings.get("automation_status") != "active":
                continue
            user_id = settings["user_id"]
            prefs = self.store.get_preferences(user_id)
            if not prefs or not prefs.get("niche"):
                continue

            tz = get_zone(settings.get("timezone") or "Asia/Kolkata")
            now_local = now_utc.astimezone(tz)
            today_str = now_local.strftime("%Y-%m-%d")

            if settings.get("last_planned_date_local") == today_str:
                continue
            if not is_scheduled_day_match(
                now_local.date(),
                frequency=settings.get("frequency", "daily"),
                days_of_week=settings.get("days_of_week") or [],
                custom_dates=settings.get("custom_dates") or [],
            ):
                continue

            mode = settings.get("automation_mode", "approval_required")
            if mode == "approval_required":
                trigger_hhmm = settings.get("approval_time_local", "07:00")
                if settings.get("separate_approval_times"):
                    ig_h, ig_m = parse_hhmm(settings.get("ig_approval_time_local", trigger_hhmm))
                    li_h, li_m = parse_hhmm(settings.get("li_approval_time_local", trigger_hhmm))
                    trigger_hhmm = f"{min((ig_h, ig_m), (li_h, li_m))[0]:02d}:{min((ig_h, ig_m), (li_h, li_m))[1]:02d}"
            else:
                # Mode B: plan ~60 minutes before earliest publish time (or immediately if within window)
                ig_h, ig_m = parse_hhmm(settings.get("ig_publish_time_local", "09:00"))
                li_h, li_m = parse_hhmm(settings.get("li_publish_time_local", "11:00"))
                earliest_min = max(0, min(ig_h * 60 + ig_m, li_h * 60 + li_m) - 60)
                trigger_hhmm = f"{earliest_min // 60:02d}:{earliest_min % 60:02d}"

            th, tm = parse_hhmm(trigger_hhmm)
            trigger_dt = datetime(now_local.year, now_local.month, now_local.day, th, tm, tzinfo=tz)
            if now_local >= trigger_dt:
                try:
                    res = self.run_daily_workflow(user_id=user_id, target_date_local=today_str)
                    triggered.append({"user_id": user_id, "result": res})
                except Exception as e:
                    logger.warning(f"Scheduled daily workflow failed for user {user_id}: {e}")

        return triggered
