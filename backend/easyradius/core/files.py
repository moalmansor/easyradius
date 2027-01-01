"""The logo of the organization. It is always drawn again, so nothing but the picture stays."""

import hashlib
import io

from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .errors import AppError
from .models import StoredFile, Tenant

SIDE = 600


def logo(db: Session, tenant: Tenant) -> bytes | None:
    return db.scalar(select(StoredFile.content).where(StoredFile.id == tenant.logo_file_id))


def set_logo(db: Session, tenant: Tenant, content: bytes | None) -> None:
    new = None
    if content is not None:
        try:
            with Image.open(io.BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as picture:
                if picture.width * picture.height > 40_000_000:
                    raise AppError("picture_unreadable")
                small = picture.convert("RGBA")
                small.thumbnail((SIDE, SIDE))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise AppError("picture_unreadable") from error
        out = io.BytesIO()
        small.save(out, "PNG", optimize=True)
        new = out.getvalue()
    old, tenant.logo_file_id = tenant.logo_file_id, None
    if new:
        row = StoredFile(
            tenant_id=tenant.id, purpose="logo", media_type="image/png", size_bytes=len(new),
            sha256=hashlib.sha256(new).digest(), content=new,
        )  # fmt: skip
        db.add(row)
        db.flush()
        tenant.logo_file_id = row.id
    db.flush()
    db.execute(delete(StoredFile).where(StoredFile.id == old))
