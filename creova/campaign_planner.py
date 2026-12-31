import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from creova.caption_optimizer import generate_reach_hashtags, strip_markdown
from creova.media_generator import ai_media_generator
from creova.multi_agents import _extract_json, _llm_available
from creova.scheduler_utils import compute_local_datetime_utc, get_zone, utc_now
from creova.store import CreovaStore

logger = logging.getLogger(__name__)

DAY_ARCS = [
    {
        "arc": "Origin & Problem",
        "title_tpl": "Day {day}: Why We Need {topic}",
        "ig_angle": "Start with the real everyday frustration around {topic} and why old approaches fall short.",
        "li_angle": "Share the core problem statement behind {topic} and what motivated a structured solution.",
        "visual_tpl": "Minimalist editorial card highlighting the core problem solved by {topic}",
    },
    {
        "arc": "How It Works",
        "title_tpl": "Day {day}: How {topic} Works Step-by-Step",
        "ig_angle": "Break down {topic} into 3 simple, scannable steps anyone can follow today.",
        "li_angle": "Walk through the practical architecture and workflow behind {topic}.",
        "visual_tpl": "Clean 3-step visual breakdown diagram for {topic}",
    },
    {
        "arc": "Real-World Example",
        "title_tpl": "Day {day}: {topic} in Action",
        "ig_angle": "Show a concrete before-and-after example of {topic} creating real clarity.",
        "li_angle": "Present a practical case study demonstrating measurable clarity from {topic}.",
        "visual_tpl": "Split before-vs-after visual illustration showing {topic} in action",
    },
    {
        "arc": "Mistakes to Avoid",
        "title_tpl": "Day {day}: 3 Mistakes to Avoid With {topic}",
        "ig_angle": "Call out 3 common traps beginners make with {topic} and the quick fix for each.",
        "li_angle": "Analyze 3 subtle failure patterns teams encounter when adopting {topic}.",
        "visual_tpl": "High-contrast checklist card contrasting common pitfalls vs best practices for {topic}",
    },
    {
        "arc": "Prompt & Playbook",
        "title_tpl": "Day {day}: The Practical Playbook for {topic}",
        "ig_angle": "Give a copy-paste prompt or template audiences can save and try immediately for {topic}.",
        "li_angle": "Share a repeatable framework professionals can apply this week for {topic}.",
        "visual_tpl": "Clean playbook card featuring a ready-to-use template for {topic}",
    },
    {
        "arc": "Behind the Scenes",
        "title_tpl": "Day {day}: Lessons Learned Building {topic}",
        "ig_angle": "Share an honest behind-the-scenes takeaway from testing and refining {topic}.",
        "li_angle": "Reflect on an architectural or product trade-off discovered while building {topic}.",
        "visual_tpl": "Warm creator-studio behind-the-scenes visual card for {topic}",
    },
    {
        "arc": "Weekly Recap & CTA",
        "title_tpl": "Day {day}: Your Next Step With {topic}",
        "ig_angle": "Summarize the week's top 3 insights on {topic} and invite questions in the comments.",
        "li_angle": "Synthesize the key lessons from this week's {topic} series and spark peer discussion.",
        "visual_tpl": "Clean weekly summary visual card wrapping up {topic}",
    },
]


class CampaignPlannerAgent:
    """Expands a single campaign topic into a multi-day, platform-native schedule with prompts and AI visuals."""

    def __init__(self, store: CreovaStore):
        self.store = store

    @staticmethod
    def default_next_week_start(tz_name: str = "Asia/Kolkata") -> str:
        tz = get_zone(tz_name)
        today = utc_now().astimezone(tz).date()
        days_until_monday = (7 - today.weekday()) % 7
        if days_until_monday == 0:
            days_until_monday = 7
        return (today + timedelta(days=days_until_monday)).strftime("%Y-%m-%d")

    def _generate_blueprint(
        self,
        *,
        topic: str,
        days: int,
        goal_or_context: str,
        prefs: dict[str, Any],
    ) -> list[dict[str, Any]]:
        niche = prefs.get("niche") or topic
        audience = prefs.get("target_audience") or "students, creators, and builders"
        tone = prefs.get("style_tone") or "clear, practical, and authentic"
        lang = prefs.get("content_language") or "English"

        if _llm_available():
            try:
                from lib.llm_client import llm_client

                prompt = (
                    "You are CREOVA's Autonomous Campaign Planner.\n"
                    f"Create a cohesive {days}-day social media campaign plan for the topic: '{topic}'.\n"
                    f"Extra Context: {goal_or_context or 'None'}\n"
                    f"Niche: {niche}. Audience: {audience}. Tone: {tone}. Language: {lang}.\n\n"
                    "Return ONLY valid JSON with key 'days' containing a list of exactly "
                    f"{days} objects, each with:\n"
                    '{"day": 1, "pillar": "...", "title": "Day 1: ...", "image_prompt": "...", '
                    '"instagram_caption": "...", "linkedin_post": "...", "hashtags": ["#tag1", ...], "reel_script": "..."}\n'
                    "Rules:\n"
                    "- Every day must cover a distinct angle (no repetitive posts).\n"
                    "- instagram_caption: line 1 scroll-stopping hook, clean spacing, save/share CTA, and 12-15 high-reach discovery + niche hashtags.\n"
                    "- linkedin_post: structured professional insights with • bullet points, discussion question, and 4-5 hashtags.\n"
                    "- image_prompt: vivid conceptual photography/3D editorial art prompt with ZERO text or words inside the image.\n"
                    "- ZERO markdown asterisks (**). Keep captions clean and ready to publish."
                )
                raw = llm_client.generate(prompt, temperature=0.55, max_tokens=2200)
                parsed = _extract_json(raw)
                if parsed and isinstance(parsed.get("days"), list) and len(parsed["days"]) >= 1:
                    return parsed["days"][:days]
            except Exception as e:
                logger.warning(f"CampaignPlannerAgent LLM fallback: {e}")

        hashtags = generate_reach_hashtags(topic, niche=niche, platform="instagram")
        li_tags = generate_reach_hashtags(topic, niche=niche, platform="linkedin")
        blueprint: list[dict[str, Any]] = []

        for idx in range(days):
            day_num = idx + 1
            arc = DAY_ARCS[idx % len(DAY_ARCS)]
            title = strip_markdown(arc["title_tpl"].format(day=day_num, topic=topic))[:80]
            ig_angle = arc["ig_angle"].format(topic=topic)
            li_angle = arc["li_angle"].format(topic=topic)
            img_prompt = arc["visual_tpl"].format(topic=topic)
            extra = f"\n\n{goal_or_context}" if goal_or_context else ""

            ig_caption = (
                f"{title}\n\n"
                f"{ig_angle}{extra}\n\n"
                f"Built for {audience} who want clarity and real progress:\n"
                "• Start with one concrete problem instead of generic theory\n"
                "• Break the solution into repeatable steps\n"
                "• Test it in 5 minutes and iterate\n\n"
                "Save this post for later and share it with someone who needs it today.\n\n"
                + " ".join(hashtags)
            )
            li_post = (
                f"{title}\n\n"
                f"{li_angle}{extra}\n\n"
                "Key takeaways for this stage:\n"
                f"• Focus area: {arc['arc']}\n"
                f"• Audience impact: Practical clarity for {audience}\n"
                "• Action step: Test one small iteration today and observe the outcome\n\n"
                f"How are you approaching {topic} right now?\n\n"
                + " ".join(li_tags)
            )
            reel_script = (
                f"[0-3s Hook] {title}\n"
                f"[3-20s Breakdown] {ig_angle}\n"
                "[20-30s CTA] Save this post and follow along for tomorrow's next step."
            )
            blueprint.append({
                "day": day_num,
                "pillar": arc["arc"],
                "title": title,
                "image_prompt": img_prompt,
                "instagram_caption": ig_caption,
                "linkedin_post": li_post,
                "hashtags": hashtags,
                "reel_script": reel_script,
            })
        return blueprint

    def plan_and_schedule_campaign(
        self,
        *,
        user_id: int = 1,
        campaign_topic: str,
        days: int = 7,
        platforms: Optional[list[str]] = None,
        start_date_local: Optional[str] = None,
        ig_publish_time_local: str = "09:00",
        li_publish_time_local: str = "11:00",
        timezone_name: str = "Asia/Kolkata",
        approval_mode: str = "already_approved",
        goal_or_context: str = "",
        videos_per_week: int = 2,
        voiceover_enabled: bool = True,
        voice: str = "professional_female",
        language: str = "en",
        music_enabled: bool = True,
        music_mood: str = "educational",
        visual_style: str = "cinematic",
        use_remote_images: Optional[bool] = None,
    ) -> dict[str, Any]:
        topic = (campaign_topic or "").strip()
        if len(topic) < 2:
            raise ValueError("Provide a campaign topic (at least 2 characters).")

        days = max(1, min(30, int(days)))
        valid_platforms = [p for p in (platforms or ["instagram", "linkedin"]) if p in ("instagram", "linkedin")]
        if not valid_platforms:
            valid_platforms = ["instagram", "linkedin"]

        tz = get_zone(timezone_name)
        prefs = self.store.get_preferences(user_id) or {}
        if start_date_local and start_date_local.strip():
            start_date = datetime.strptime(start_date_local.strip(), "%Y-%m-%d").date()
        else:
            start_date = utc_now().astimezone(tz).date() + timedelta(days=1)

        t0 = time.perf_counter()
        run_id = f"camp_{uuid.uuid4().hex[:8]}"
        blueprint = self._generate_blueprint(
            topic=topic,
            days=days,
            goal_or_context=goal_or_context,
            prefs=prefs,
        )

        approval_status = "approved" if approval_mode == "already_approved" else "pending_approval"
        publish_status = "scheduled" if approval_status == "approved" else "pending_approval"

        first_utc, _ = compute_local_datetime_utc(start_date, ig_publish_time_local if "instagram" in valid_platforms else li_publish_time_local, timezone_name)
        schedule_id = self.store.create_schedule(
            title=f"{days}-Day Campaign: {topic[:50]}",
            mode="ai_campaign",
            platforms=valid_platforms,
            frequency="daily",
            publish_time_ist=ig_publish_time_local,
            approval_mode=approval_mode,
            status="active",
            next_run_at_utc=first_utc,
        )

        videos_per_week = max(0, min(7, int(videos_per_week)))
        if videos_per_week == 0:
            video_slots_in_week: set[int] = set()
        else:
            step = 7.0 / videos_per_week
            video_slots_in_week = {min(6, int(round(i * step + 1)) % 7) for i in range(videos_per_week)}

        created_items: list[dict[str, Any]] = []
        for idx, day_spec in enumerate(blueprint):
            plan_date = start_date + timedelta(days=idx)
            plan_date_str = plan_date.strftime("%Y-%m-%d")
            title = strip_markdown(str(day_spec.get("title") or f"Day {idx + 1}: {topic}"))[:80]
            pillar = strip_markdown(str(day_spec.get("pillar") or f"Day {idx + 1}"))
            img_prompt = strip_markdown(str(day_spec.get("image_prompt") or title))
            hashtags = [str(h) for h in (day_spec.get("hashtags") or []) if str(h).strip()]
            if len(hashtags) < 8:
                hashtags = generate_reach_hashtags(f"{topic} {title}", platform="instagram")
            hashtags = hashtags[:15]
            is_video_day = (idx % 7) in video_slots_in_week
            reel_script = strip_markdown(str(day_spec.get("reel_script") or "")) if is_video_day else ""

            for plat in valid_platforms:
                hhmm = ig_publish_time_local if plat == "instagram" else li_publish_time_local
                pub_utc_iso, pub_local_label = compute_local_datetime_utc(plan_date, hhmm, timezone_name)
                caption = strip_markdown(
                    str(
                        day_spec.get("instagram_caption" if plat == "instagram" else "linkedin_post")
                        or day_spec.get("caption")
                        or title
                    )
                )
                if plat == "instagram" and caption.count("#") < 6:
                    caption = f"{caption}\n\n{' '.join(hashtags[:14])}"

                cal_id = self.store.add_calendar_entry(
                    user_id=user_id,
                    plan_date_local=plan_date_str,
                    platform=plat,
                    pillar=pillar,
                    topic=title,
                    angle=img_prompt,
                    content_format="reel" if (is_video_day and plat == "instagram") else ("video" if is_video_day else "image"),
                    trend_source=f"Campaign: {topic}",
                )

                # Generate MP4 video/Reel on scheduled video days (e.g. twice a week) or AI image on image days
                if is_video_day:
                    gen_media = ai_media_generator.generate_video_for_post(
                        title=title,
                        caption=caption,
                        reel_script=reel_script,
                        platform=plat,
                        pillar=pillar,
                        visual_suggestion=img_prompt,
                        voiceover_enabled=voiceover_enabled,
                        voice=voice,
                        language=language,
                        music_enabled=music_enabled,
                        music_mood=music_mood,
                        visual_style=visual_style,
                        use_remote=use_remote_images,
                        theme_idx=idx,
                    )
                else:
                    gen_media = ai_media_generator.generate_for_post(
                        title=title,
                        caption=caption,
                        platform=plat,
                        pillar=pillar,
                        visual_suggestion=img_prompt,
                        hashtags=hashtags,
                        use_remote=use_remote_images,
                        theme_idx=idx,
                    )

                item_id = self.store.create_item(
                    schedule_id=schedule_id,
                    user_id=user_id,
                    mode="ai_automation",
                    title=title,
                    platform=plat,
                    media_type=gen_media["media_type"],
                    raw_input=topic,
                    caption=caption,
                    instagram_version=caption if plat == "instagram" else "",
                    linkedin_version=caption if plat == "linkedin" else "",
                    hashtags=hashtags,
                    reel_script=reel_script if plat == "instagram" else "",
                    visual_suggestion=img_prompt,
                    media_path=gen_media["media_path"],
                    media_url=gen_media["media_url"],
                    approval_status=approval_status,
                    publish_status=publish_status,
                    scheduled_for_utc=pub_utc_iso,
                    scheduled_for_ist=pub_local_label,
                    timezone_name=timezone_name,
                    approval_deadline_utc=pub_utc_iso,
                    quality_score=92,
                    quality_notes=[f"Campaign Planner generated {gen_media['media_type']} ({gen_media['generator_source']}) + high-reach caption."],
                    pillar=pillar,
                    queue_position=idx + 1,
                )

                post_id = self.store.create_generated_post(
                    user_id=user_id,
                    calendar_id=cal_id,
                    schedule_id=schedule_id,
                    item_id=item_id,
                    platform=plat,
                    content_format=gen_media["media_type"],
                    title=title,
                    caption=caption,
                    hashtags=hashtags,
                    reel_script=reel_script if plat == "instagram" else "",
                    visual_suggestion=img_prompt,
                    quality_score=92,
                    approval_status=approval_status,
                    publish_status=publish_status,
                    scheduled_for_utc=pub_utc_iso,
                    scheduled_for_local=pub_local_label,
                    timezone=timezone_name,
                )
                self.store.save_post_media(
                    user_id=user_id,
                    post_id=post_id,
                    item_id=item_id,
                    media_type=gen_media["media_type"],
                    filename=gen_media["filename"],
                    storage_path=gen_media["media_path"],
                    public_url=gen_media["media_url"],
                    mime_type="video/mp4" if gen_media["media_url"].endswith(".mp4") else "image/jpeg",
                    size_bytes=gen_media["size_bytes"],
                )

                item = self.store.get_item(item_id)
                created_items.append(item)
                if approval_mode == "require_approval":
                    self.store.create_approval_request(
                        user_id=user_id,
                        post_id=post_id,
                        item_id=item_id,
                        platform=plat,
                        planned_publish_utc=pub_utc_iso,
                        planned_publish_local=pub_local_label,
                        approval_deadline_utc=pub_utc_iso,
                        notification_idempotency_key=f"camp-{run_id}-d{idx+1}-{plat}",
                    )

        ms = int((time.perf_counter() - t0) * 1000)
        self.store.add_agent_execution_log(
            user_id=user_id,
            workflow_run_id=run_id,
            agent_name="CampaignPlannerAgent",
            stage="campaign_schedule",
            status="completed",
            summary=f"Created {days}-day '{topic}' campaign ({len(created_items)} scheduled posts with AI visuals).",
            duration_ms=ms,
        )
        self.store.add_log(
            "CampaignPlannerAgent",
            f"Generated {days}-day '{topic}' campaign starting {start_date.strftime('%Y-%m-%d')} ({len(created_items)} posts with AI images).",
            level="success",
            schedule_id=schedule_id,
        )

        return {
            "campaign_run_id": run_id,
            "schedule": self.store.get_schedule(schedule_id),
            "start_date_local": start_date.strftime("%Y-%m-%d"),
            "days": days,
            "platforms": valid_platforms,
            "items": created_items,
        }
