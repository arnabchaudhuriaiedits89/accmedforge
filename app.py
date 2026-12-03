import hmac
import os
from typing import Optional
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr

app = FastAPI(title="ACC Med Forge")

os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

BREVO_API_KEY = os.getenv("BREVO_API_KEY", "").strip()
BREVO_SMTP_KEY = os.getenv("BREVO_SMTP_KEY", os.getenv("BREVO_SNTP_KEY", "")).strip()
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "support@accmedforge.in").strip()
SENDER_NAME = os.getenv("SENDER_NAME", "ACC Med Forge").strip()
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip()
ADMIN_PASSWORD = (os.getenv("ADMIN_PASSWORD") or "MeherArnab1989").strip()
AUTH_SECRET = os.getenv("AUTH_SECRET", "accmedforge-dev-secret").strip()


class SendOtpRequest(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = ""
    otp: str


class AdminAuthRequest(BaseModel):
    password: str


@app.get("/")
async def read_index():
    return FileResponse(os.path.join("static", "index.html"))


@app.get("/health")
async def health_check():
    return {
        "status": "live",
        "site": "accmedforge.in",
        "brevo_configured": bool(BREVO_API_KEY),
        "sender_email": SENDER_EMAIL,
        "admin_password_configured": bool(ADMIN_PASSWORD),
    }


@app.post("/api/admin-auth")
async def admin_auth(payload: AdminAuthRequest):
    provided = (payload.password or "").strip()
    if provided and hmac.compare_digest(provided, ADMIN_PASSWORD):
        return {
            "authorized": True,
            "message": "Admin authenticated.",
        }

    return JSONResponse(
        status_code=401,
        content={
            "authorized": False,
            "message": "Invalid admin password.",
        },
    )


@app.post("/api/send-otp")
async def send_otp(payload: SendOtpRequest):
    otp_code = payload.otp.strip()
    if len(otp_code) != 6 or not otp_code.isdigit():
        raise HTTPException(status_code=400, detail="OTP must be a 6-digit number.")

    if not BREVO_API_KEY:
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "message": "BREVO_API_KEY is not configured in environment variables.",
            },
        )

    html_content = f"""
    <div style="font-family: Inter, Arial, sans-serif; max-width: 520px; margin: 0 auto; background: #0f172a; color: #f8fafc; padding: 24px; border-radius: 16px; border: 1px solid #334155;">
      <h2 style="margin: 0 0 12px; color: #38bdf8;">ACC Med Forge Account Verification</h2>
      <p style="margin: 0 0 12px; color: #e2e8f0;">Hello {payload.name},</p>
      <p style="margin: 0 0 16px; color: #cbd5e1;">Use the 6-digit OTP below to verify your account on <strong>ACC Med Forge</strong>:</p>
      <div style="font-size: 28px; font-weight: 800; letter-spacing: 6px; text-align: center; background: #1e293b; color: #34d399; padding: 14px; border-radius: 12px; border: 1px solid #38bdf8;">
        {otp_code}
      </div>
      <p style="margin: 16px 0 0; font-size: 12px; color: #94a3b8;">If you did not request this verification code, please ignore this email.</p>
    </div>
    """

    brevo_payload = {
        "sender": {"name": SENDER_NAME, "email": SENDER_EMAIL},
        "to": [{"email": str(payload.email), "name": payload.name}],
        "subject": f"{otp_code} is your ACC Med Forge Verification OTP",
        "htmlContent": html_content,
    }

    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                json=brevo_payload,
                headers=headers,
            )

        if response.status_code in (200, 201, 202):
            return {
                "status": "sent",
                "message": f"OTP sent to {payload.email} via Brevo.",
                "otp": otp_code,
            }

        return JSONResponse(
            status_code=response.status_code,
            content={
                "status": "error",
                "message": "Brevo API rejected the email request.",
                "brevo_response": response.text,
            },
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to reach Brevo API: {str(exc)}",
        )
