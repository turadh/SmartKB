"""Append-only audit rows. Passwords, keys, and tokens must not be put in summary."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.platform import AuditLog, Notification


def record(
    db: Session,
    *,
    actor_id: int | None,
    action: str,
    object_type: str,
    object_id: str | None,
    summary: str,
    ip: str | None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            object_type=object_type,
            object_id=object_id,
            summary=summary[:500],
            ip=ip,
        )
    )


def notify(
    db: Session,
    user_id: int,
    title: str,
    body: str,
    *,
    category: str = "system",
    priority: str = "normal",
    link: str | None = None,
) -> None:
    db.add(
        Notification(
            user_id=user_id,
            title=title[:120],
            body=body,
            category=category[:32],
            priority=priority[:16],
            link=link[:200] if link else None,
        )
    )
    _deliver(db, title, body)


def _deliver(db: Session, title: str, body: str) -> None:
    from app.models.platform import DeliveryLog
    from app.settings_store import settings_map

    values = settings_map(db)
    if values.get("webhook_enabled") == "1":
        url = values.get("webhook_url", "").strip()
        if not url:
            db.add(DeliveryLog(channel="webhook", status="failed", detail="未配置 Webhook 地址"))
        else:
            db.add(DeliveryLog(channel="webhook", status=_post_webhook(url, title, body), detail=url[:300]))
    if values.get("smtp_host", "").strip():
        db.add(DeliveryLog(channel="email", status=_send_mail(values, title, body), detail=values.get("smtp_to", "")[:300] or "未配置收件人"))


def _post_webhook(url: str, title: str, body: str) -> str:
    import httpx

    try:
        response = httpx.post(url, json={"title": title, "body": body}, timeout=2)
    except httpx.HTTPError:
        return "failed"
    return "sent" if response.status_code < 400 else "failed"


def _send_mail(values: dict[str, str], title: str, body: str) -> str:
    import smtplib
    from email.message import EmailMessage

    recipient = values.get("smtp_to", "").strip()
    host = values.get("smtp_host", "").strip()
    if not recipient or not host:
        return "failed"
    message = EmailMessage()
    message["Subject"] = title[:120]
    message["From"] = values.get("smtp_user", "").strip() or "smartkb@localhost"
    message["To"] = recipient
    message.set_content(body)
    port = int(values.get("smtp_port") or "25")
    try:
        with smtplib.SMTP(host, port, timeout=3) as client:
            password = values.get("smtp_password", "").strip()
            if password:
                from app.secrets import decrypt_secret

                plain = decrypt_secret(password) or ""
                if plain:
                    client.starttls()
                    client.login(message["From"], plain)
            client.send_message(message)
    except (OSError, smtplib.SMTPException):
        return "failed"
    return "sent"
