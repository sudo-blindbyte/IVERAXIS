"""Public contact form endpoint."""
from html import escape

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from . import mail
from .config import CONTACT_TO
from .db import get_db
from .models import ContactMessage
from .ratelimit import client_ip, throttle

router = APIRouter(prefix="/api/contact", tags=["contact"])


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    message: str = Field(min_length=5, max_length=4000)


@router.post("", status_code=202, dependencies=[Depends(throttle)])
def submit_contact(body: ContactIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    msg = ContactMessage(name=body.name.strip(), email=body.email.lower(), message=body.message.strip(), ip=ip)
    db.add(msg)
    db.commit()
    try:
        mail.send(
            CONTACT_TO,
            f"[Iveraxis Contact] Message from {msg.name}",
            f"<p><b>From:</b> {escape(msg.name)} ({escape(msg.email)})</p><p>{escape(msg.message)}</p>",
        )
    except Exception:
        pass
    return {"message": "Message received. We will reply by email soon."}
