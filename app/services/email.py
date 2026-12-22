import httpx
from app.config import settings


async def send_email(*, to: str, subject: str, html: str) -> bool:
    if not settings.resend_api_key:
        return False
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={"from": settings.email_from, "to": [to], "subject": subject, "html": html},
        )
        response.raise_for_status()
    return True


async def send_code(to: str, code: str, purpose: str) -> bool:
    if purpose == "email_verification":
        subject, heading = "Verify your DocMind email", "Verify your email address"
    else:
        subject, heading = "Reset your DocMind password", "Reset your password"
    html = f"""<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#182033'>
      <h2>{heading}</h2><p>Enter this verification code in DocMind:</p>
      <div style='font-size:30px;font-weight:700;letter-spacing:8px;padding:18px 0'>{code}</div>
      <p>This code expires in 10 minutes. If you did not request it, you can ignore this email.</p>
    </div>"""
    return await send_email(to=to, subject=subject, html=html)
