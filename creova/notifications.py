import html
import logging
import smtplib
from email.message import EmailMessage
from typing import Any, Optional

from core.config import config
from creova.store import CreovaStore

logger = logging.getLogger(__name__)


class NotificationService:
    """Delivers idempotent notifications via In-App, Telegram, and Email."""

    def __init__(self, store: CreovaStore):
        self.store = store

    def dispatch(
        self,
        *,
        user_id: int,
        category: str,
        title: str,
        message: str,
        channels: Optional[list[str]] = None,
        payload: Optional[dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        recipient_email: str = "",
        telegram_chat_id: str = "",
    ) -> dict[str, Any]:
        selected = channels or ["in_app"]
        results: dict[str, str] = {}

        if "in_app" in selected or True:
            in_app_key = f"{idempotency_key}:in_app" if idempotency_key else None
            notif_id = self.store.create_notification(
                user_id=user_id,
                category=category,
                channel="in_app",
                title=title,
                message=message,
                payload=payload or {},
                idempotency_key=in_app_key,
                delivery_status="delivered",
            )
            results["in_app"] = "delivered" if notif_id else "deduplicated"

        if "telegram" in selected:
            tg_key = f"{idempotency_key}:telegram" if idempotency_key else None
            if tg_key:
                existing = self.store.create_notification(
                    user_id=user_id,
                    category=category,
                    channel="telegram",
                    title=title,
                    message=message,
                    payload=payload or {},
                    idempotency_key=tg_key,
                    delivery_status="queued",
                )
                if existing is None:
                    results["telegram"] = "deduplicated"
                else:
                    results["telegram"] = self._send_telegram(title, message, telegram_chat_id)
            else:
                results["telegram"] = self._send_telegram(title, message, telegram_chat_id)

        if "email" in selected:
            em_key = f"{idempotency_key}:email" if idempotency_key else None
            if em_key:
                existing = self.store.create_notification(
                    user_id=user_id,
                    category=category,
                    channel="email",
                    title=title,
                    message=message,
                    payload=payload or {},
                    idempotency_key=em_key,
                    delivery_status="queued",
                )
                if existing is None:
                    results["email"] = "deduplicated"
                else:
                    results["email"] = self._send_email(title, message, recipient_email)
            else:
                results["email"] = self._send_email(title, message, recipient_email)

        return results

    @staticmethod
    def _send_telegram(title: str, message: str, chat_id: str = "") -> str:
        target_chat = chat_id or config.TELEGRAM_CHAT_ID
        if not (config.TELEGRAM_BOT_TOKEN and target_chat):
            return "skipped_unconfigured"
        try:
            from lib.telegram_bot import telegram_bot

            text = f"<b>{html.escape(title)}</b>\n\n{html.escape(message)}"
            resp = telegram_bot.send_message(text, chat_id=target_chat)
            return "delivered" if resp and resp.get("ok") else "failed"
        except Exception as e:
            logger.warning(f"Telegram notification failed: {e}")
            return "failed"

    @staticmethod
    def _send_email(title: str, message: str, recipient_email: str = "") -> str:
        if not (config.SMTP_HOST and recipient_email):
            return "skipped_unconfigured"
        try:
            msg = EmailMessage()
            msg["Subject"] = f"[CREOVA] {title}"
            msg["From"] = config.SMTP_FROM or config.SMTP_USER or "noreply@creova.ai"
            msg["To"] = recipient_email
            msg.set_content(message)

            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as server:
                server.starttls()
                if config.SMTP_USER and config.SMTP_PASSWORD:
                    server.login(config.SMTP_USER, config.SMTP_PASSWORD)
                server.send_message(msg)
            return "delivered"
        except Exception as e:
            logger.warning(f"Email notification failed: {e}")
            return "failed"

    def send_approval_notification(
        self,
        *,
        user_id: int,
        item: dict,
        settings: dict,
        idempotency_key: str,
    ) -> dict[str, str]:
        platform = str(item.get("platform", "")).title()
        planned_time = item.get("scheduled_for_ist") or item.get("scheduled_for_utc") or "Scheduled slot"
        hashtags = " ".join(item.get("hashtags") or [])
        preview = (item.get("caption") or "")[:360]
        title = f"Approval Needed: {platform} Post Ready ({planned_time})"
        message = (
            f"Platform: {platform}\n"
            f"Planned Publish Time: {planned_time}\n"
            f"Title: {item.get('title', '')}\n"
            f"Media: {item.get('media_type', 'text')} ({item.get('media_url') or 'No media attached'})\n\n"
            f"Caption Preview:\n{preview}\n\n"
            f"Hashtags: {hashtags}\n\n"
            "Open the CREOVA Approval Inbox to Approve, Edit, or Reject before the deadline."
        )
        payload = {
            "item_id": item["id"],
            "platform": item.get("platform"),
            "title": item.get("title"),
            "caption": item.get("caption"),
            "hashtags": item.get("hashtags") or [],
            "media_url": item.get("media_url") or "",
            "media_type": item.get("media_type") or "text",
            "planned_publish_time": planned_time,
            "actions": ["approve", "edit", "reject"],
        }
        return self.dispatch(
            user_id=user_id,
            category="approval_request",
            title=title,
            message=message,
            channels=settings.get("notification_channels") or ["in_app"],
            payload=payload,
            idempotency_key=idempotency_key,
            recipient_email=settings.get("notification_email", ""),
            telegram_chat_id=settings.get("telegram_chat_id", ""),
        )

    def send_publish_notification(
        self,
        *,
        user_id: int,
        item: dict,
        success: bool,
        delivery_mode: str,
        settings: Optional[dict] = None,
        error: str = "",
    ) -> dict[str, str]:
        platform = str(item.get("platform", "")).title()
        mode_tag = " [Sandbox Demo]" if delivery_mode == "sandbox_demo" else ""
        if success:
            title = f"Published to {platform}{mode_tag}: {item.get('title', '')[:60]}"
            message = (
                f"Post #{item['id']} was dispatched to {platform}{mode_tag}.\n"
                f"External ID: {item.get('external_post_id') or 'N/A'}"
            )
            category = "publish_success"
        else:
            title = f"Publishing Failed on {platform}: {item.get('title', '')[:60]}"
            message = f"Post #{item['id']} failed on {platform}.\nReason: {error}"
            category = "publish_failure"

        channels = (settings or {}).get("notification_channels") or ["in_app"]
        return self.dispatch(
            user_id=user_id,
            category=category,
            title=title,
            message=message,
            channels=channels,
            payload={"item_id": item["id"], "platform": item.get("platform"), "delivery_mode": delivery_mode},
            idempotency_key=f"pub-{item['id']}-{'ok' if success else 'err'}-{item.get('retry_count', 0)}",
            recipient_email=(settings or {}).get("notification_email", ""),
            telegram_chat_id=(settings or {}).get("telegram_chat_id", ""),
        )
