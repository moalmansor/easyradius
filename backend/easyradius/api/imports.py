"""Many users from a file. First a preview that shows every mistake; nothing is saved before the second step."""

import base64
import json
import re
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, Query, Response
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import func, select

from ..core import access, crypto, people, tables
from ..core.audit import record
from ..core.errors import AppError
from ..core.models import BulkOperation, Plan, User, UserCredential
from .deps import Caller, needs
from .schemas import Email, Language, Shape
from .users import Username

router = APIRouter(prefix="/users", tags=["Import"])
Manager = Annotated[Caller, Depends(needs("users.manage"), scope="function")]
File = Annotated[bytes, Body(media_type="application/octet-stream")]
_username: TypeAdapter[str] = TypeAdapter(Username)
_email: TypeAdapter[str] = TypeAdapter(Email)
SHOWN = 200

# What people write above a column. The first one is the one in our template.
HEADINGS = {
    "username": ("User name", "اسم المستخدم", "username", "login", "user", "المستخدم"),
    "full_name": ("Full name", "الاسم الكامل", "name", "fullname", "display name", "الاسم"),
    "email": ("Email", "البريد الإلكتروني", "e-mail", "mail", "email address", "البريد"),
    "phone": ("Phone", "الهاتف", "mobile", "telephone", "phone number", "رقم الهاتف", "الجوال", "الموبايل"),
    "reference_number": ("Number", "الرقم", "student number", "employee number", "student id", "employee id", "id",
                         "رقم الطالب", "رقم الموظف", "الرقم الوظيفي", "الرقم الجامعي"),
    "plan": ("Plan", "الباقة", "class", "group", "الصف", "المجموعة"),
    "expires_at": ("Ends on", "ينتهي في", "end date", "expires", "expiry", "تاريخ الانتهاء"),
    "password": ("Password", "كلمة المرور", "pass"),
    "notes": ("Notes", "ملاحظات", "note", "comment"),
}  # fmt: skip
YEAR = ("reference_number", "plan", "expires_at")
LIMITS = {"full_name": 200, "phone": 200, "reference_number": 200, "notes": 2000}


class Problem(BaseModel):
    """`suggestion` is a value that would be right."""

    row: int
    name: str
    code: Literal[
        "name_needed", "name_wrong", "name_taken", "twice", "plan_unknown", "email_wrong", "date_wrong",
        "password_wrong", "number_taken", "number_needed", "number_unknown", "too_long",
    ]  # fmt: skip
    suggestion: str | None = None


class Preview(BaseModel):
    """Nothing is saved yet. `id` is for the second step, within 24 hours."""

    id: UUID
    ready: int
    new: int
    changed: int
    wrong: int
    problems: list[Problem]
    columns: list[str]
    ignored: list[str]
    sample: list[dict[str, str]]


class Made(BaseModel):
    username: str
    full_name: str | None
    password: str


class Imported(BaseModel):
    """`passwords`: those that the system made. They are shown only this once."""

    id: UUID
    new: int
    changed: int
    undo_until: datetime
    passwords: list[Made]


class Person(BaseModel):
    username: str
    full_name: str | None
    plan: str | None


class YearPreview(BaseModel):
    id: UUID
    moves: int
    leaves: int
    wrong: int
    problems: list[Problem]
    leaving: list[Person]
    plans: list[UUID]  # whose people count as gone when the file does not name them


class YearApply(Shape):
    """People who are not in the file are only touched with a clear yes."""

    disable_missing: bool = False


# ---------------------------------------------------------------- reading the file
def _plain(heading: str) -> str:
    return re.sub(r"[\s_*:]+", " ", heading).strip().casefold()


_KNOWN = {_plain(name): field for field, names in HEADINGS.items() for name in names}


def _columns(head: list[str], needed: str) -> tuple[dict[str, int], list[str]]:
    found: dict[str, int] = {}
    ignored = []
    for place, heading in enumerate(head):
        field = _KNOWN.get(_plain(heading))
        if field and field not in found:
            found[field] = place
        elif heading:
            ignored.append(heading[:60])
    if needed not in found:
        raise AppError("column_missing", column=" / ".join(HEADINGS[needed][:2]))
    return found, ignored


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _end(value: str, zone: str) -> datetime:
    """The day is included: “ends on 30 June” means until midnight after it."""
    value = value.translate(_DIGITS).split(" ")[0]
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            day = datetime.strptime(value, pattern).date()
        except ValueError:
            continue
        if 2000 <= day.year <= 2200:
            return end_of(day, zone)
    raise ValueError(value)


def end_of(day: date, zone: str) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(), ZoneInfo(zone)).astimezone(UTC)


def _fix_name(value: str) -> str | None:
    fixed = re.sub(r"\s+", ".", value.strip().lower())
    fixed = re.sub(r"[^\w.@+\-]", "", fixed)[:64]
    return fixed or None


def _plans(who: Caller) -> dict[str, Plan]:
    return {p.name.casefold(): p for p in who.db.scalars(select(Plan).where(Plan.archived_at.is_(None)))}


def _people(who: Caller) -> list[User]:
    return list(who.db.scalars(select(User).where(User.deleted_at.is_(None))))


def _keep(who: Caller, kind: str, rows: list[dict[str, Any]], more: dict[str, Any], good: int) -> UUID:
    """A file can hold passwords, so the rows wait encrypted. They are removed at the second step or in the night."""
    packed = json.dumps({"rows": rows, **more}).encode()
    operation = BulkOperation(
        tenant_id=who.tenant.id, kind=kind, status="preview", created_by=who.admin.id, total=len(rows), succeeded=good
    )
    who.db.add(operation)
    who.db.flush()
    sealed = crypto.encrypt(packed, f"bulk_operations.{operation.id}")
    operation.parameters = {"sealed": base64.b64encode(sealed).decode()}
    return operation.id


def _open(who: Caller, operation_id: UUID, kind: str) -> tuple[BulkOperation, dict[str, Any]]:
    operation = who.db.get(BulkOperation, operation_id, with_for_update=True)
    old = datetime.now(UTC) - timedelta(hours=24)
    if operation is None or operation.kind != kind or operation.status != "preview" or operation.created_at < old:
        raise AppError("preview_gone")
    packed = crypto.decrypt(base64.b64decode(operation.parameters["sealed"]), f"bulk_operations.{operation.id}")
    operation.parameters = {}
    return operation, json.loads(packed)


@router.get("/import/template", response_class=Response)
def template(
    who: Manager, format: Literal["xlsx", "csv"] = "xlsx", language: Annotated[Language | None, Query()] = None
) -> Response:
    """An empty table with one example."""
    arabic = (language or who.language) == "ar"
    plan = who.db.scalar(select(Plan.name).where(Plan.is_default)) or ""
    example = {
        "username": "lina.h", "full_name": "لينا هارت" if arabic else "Lina Hart", "email": "lina@example.com",
        "phone": "", "reference_number": "1204", "plan": plan, "expires_at": "2030-06-30", "password": "", "notes": "",
    }  # fmt: skip
    rows = [[names[arabic] for names in HEADINGS.values()], [example[k] for k in HEADINGS]]
    content = tables.write_csv(rows) if format == "csv" else tables.write_xlsx(rows, right_to_left=arabic)
    headers = {"Content-Disposition": f'attachment; filename="users.{format}"'}
    media = "text/csv; charset=utf-8" if format == "csv" else tables.XLSX
    return Response(content, media_type=media, headers=headers)


# ---------------------------------------------------------------- new users
def _check(
    row: dict[str, str], zone: str, plans: dict[str, Plan], by_name: dict[str, User], by_number: dict[str, User],
    names: Counter[str], numbers: Counter[str], update: bool,
) -> tuple[dict[str, Any], str | None, str | None]:  # fmt: skip
    """The clean values, or the first mistake and a value that would be right."""
    name, number = row.get("username", ""), row.get("reference_number", "")
    clean: dict[str, Any] = {k: v for k, v in row.items() if v}
    if not name:
        return clean, "name_needed", None
    try:
        _username.validate_python(name)
    except ValidationError:
        return clean, "name_wrong", _fix_name(name)
    if names[name.casefold()] > 1:
        return clean, "twice", None
    there = by_name.get(name.casefold())
    if there and (not update or there.kind != "person"):
        return clean, "name_taken", None
    clean["id"] = str(there.id) if there else None
    if number and (numbers[number] > 1 or by_number.get(number) not in {None, there}):
        return clean, "number_taken", None
    if any(len(row.get(k, "")) > limit for k, limit in LIMITS.items()):
        return clean, "too_long", None
    if email := row.get("email"):
        try:
            clean["email"] = _email.validate_python(email)
        except ValidationError:
            return clean, "email_wrong", None
    if plan := row.get("plan"):
        if plan.casefold() not in plans:
            return clean, "plan_unknown", None
        clean["plan"] = str(plans[plan.casefold()].id)
    if end := row.get("expires_at"):
        try:
            clean["expires_at"] = _end(end, zone).isoformat()
        except ValueError:
            return clean, "date_wrong", "2030-06-30"
    password = row.get("password", "")
    if password and not (8 <= len(password) <= 128 and password.isprintable()):
        return clean, "password_wrong", None
    return clean, None, None


def _cells(row: list[str], columns: dict[str, int]) -> dict[str, str]:
    return {k: row[place] if place < len(row) else "" for k, place in columns.items()}


@router.post("/import")
def preview(who: Manager, content: File, update: bool = False) -> Preview:
    """CSV or Excel, up to 5,000 rows. With `update`, people who are already there get the new values.
    Their passwords stay as they are."""
    head, rows = tables.read(content)
    columns, ignored = _columns(head, "username")
    found = [(number, _cells(row, columns)) for number, row in rows]
    plans, everyone = _plans(who), _people(who)
    by_name = {u.username.casefold(): u for u in everyone}
    by_number = {u.reference_number: u for u in everyone if u.reference_number}
    names = Counter(r["username"].casefold() for _, r in found)
    numbers = Counter(r.get("reference_number", "") for _, r in found)
    good, problems = [], []
    for number, row in found:
        clean, code, hint = _check(row, who.tenant.time_zone, plans, by_name, by_number, names, numbers, update)
        if code:
            problems.append(Problem(row=number, name=row["username"][:64], code=code, suggestion=hint))  # type: ignore[arg-type]
        else:
            good.append(clean)
    changed = sum(1 for r in good if r["id"])
    sample = [{k: "•••" if k == "password" and v else v for k, v in r.items()} for _, r in found[:5]]
    return Preview(
        id=_keep(who, "import", good, {}, len(good)),
        ready=len(good),
        new=len(good) - changed,
        changed=changed,
        wrong=len(problems),
        problems=problems[:SHOWN],
        columns=list(columns),
        ignored=ignored,
        sample=sample,
    )


FIELDS = ("full_name", "email", "phone", "reference_number", "notes")


def _taken_meanwhile(who: Caller, rows: list[dict[str, Any]]) -> bool:
    names = [r["username"].casefold() for r in rows if not r["id"]]
    query = (
        select(func.count()).select_from(User).where(func.lower(User.username).in_(names), User.deleted_at.is_(None))
    )
    return bool(who.db.scalar(query))


@router.post("/import/{operation_id}/apply")
def apply(operation_id: UUID, who: Manager) -> Imported:
    """Saves the good rows of the preview, all or none."""
    operation, packed = _open(who, operation_id, "import")
    rows: list[dict[str, Any]] = packed["rows"]
    if not rows:
        raise AppError("file_empty")
    if _taken_meanwhile(who, rows):
        raise AppError("preview_gone")
    now = datetime.now(UTC)
    plans = {str(p.id): p for p in _plans(who).values()}
    default = next((p for p in plans.values() if p.is_default), None)
    there = {str(u.id): u for u in who.db.scalars(select(User).where(User.id.in_([r["id"] for r in rows if r["id"]])))}
    before: dict[str, dict[str, Any]] = {}
    made: list[tuple[User, str, bool]] = []
    for row in rows:
        user = there.get(row["id"] or "")
        if user is None:
            user = User(id=UUID(bytes=crypto.random_id()), tenant_id=who.tenant.id, username=row["username"])
            password = row.get("password") or access.new_user_password()
            made.append((user, password, "password" not in row))
            who.db.add(user)
        else:
            before[str(user.id)] = people.snapshot(user) | {k: getattr(user, k) for k in FIELDS}
        for field in FIELDS:
            if field in row:
                setattr(user, field, row[field])
        if "plan" in row or str(user.id) not in before:
            plan = plans.get(row["plan"]) if "plan" in row else default
            access.give_plan(user, plan, now)
        if "expires_at" in row:
            user.expires_at = datetime.fromisoformat(row["expires_at"])
        user.updated_at = now
    people.flush_or_taken(who.db)
    _passwords(who, [(user.id, password) for user, password, _ in made])
    access.write_user_answers(who.db, [UUID(i) for i in before])
    access.check_connections(who.db, [UUID(i) for i in before])
    people.keep(who.db, who.tenant.id, who.admin.id, "import", before, [u.id for u, _, _ in made], into=operation)
    changes = {"new": {"from": None, "to": len(made)}, "changed": {"from": None, "to": len(before)}}
    record(who.db, who.actor, who.tenant.id, "user.import", "user", None, None, changes)
    assert operation.undo_until is not None  # set by keep()
    return Imported(
        id=operation.id,
        new=len(made),
        changed=len(before),
        undo_until=operation.undo_until,
        passwords=[Made(username=u.username, full_name=u.full_name, password=p) for u, p, ours in made if ours],
    )


def _passwords(who: Caller, rows: list[tuple[UUID, str]]) -> None:
    """Making strong hashes takes time on purpose, so all processors help."""
    make: Callable[[tuple[UUID, str]], UserCredential] = access.credential_maker(who.db, who.tenant.id)
    with ThreadPoolExecutor() as pool:
        who.db.add_all(pool.map(make, rows))
    who.db.flush()


# ---------------------------------------------------------------- a new school year
@router.post("/year-change")
def year_preview(
    who: Manager, content: File, plans: Annotated[list[UUID] | None, Query(max_length=100)] = None
) -> YearPreview:
    """A file with the number of each person, the new plan and, if you like, the new end.
    `plans`: whose people count as gone when the file does not name them (for example the plans of all students).
    Without it, these are the plans that the people in the file have now, so that nobody else is ever touched."""
    head, rows = tables.read(content)
    columns, _ = _columns(head, "reference_number")
    known = _plans(who)
    everyone = [u for u in _people(who) if u.kind == "person" and u.reference_number]
    by_number = {str(u.reference_number): u for u in everyone}
    cells = [(number, _cells(row, {k: v for k, v in columns.items() if k in YEAR})) for number, row in rows]
    numbers = Counter(r["reference_number"] for _, r in cells)
    good, problems = [], []
    for number, row in cells:
        key, plan, end = row["reference_number"], row.get("plan", ""), row.get("expires_at", "")
        code, hint = None, None
        clean: dict[str, Any] = {}
        if not key:
            code = "number_needed"
        elif numbers[key] > 1:
            code = "twice"
        elif key not in by_number:
            code = "number_unknown"
        elif plan and plan.casefold() not in known:
            code = "plan_unknown"
        else:
            clean = {"id": str(by_number[key].id), "plan": str(known[plan.casefold()].id) if plan else None}
            try:
                clean["expires_at"] = _end(end, who.tenant.time_zone).isoformat() if end else None
            except ValueError:
                code, hint = "date_wrong", "2030-06-30"
        if code:
            problems.append(Problem(row=number, name=key[:64], code=code, suggestion=hint))  # type: ignore[arg-type]
        else:
            good.append(clean)
    if plans is None:
        plans = sorted({p for key, _ in numbers.items() if key in by_number and (p := by_number[key].plan_id)})
    leaving = [u for u in everyone if u.plan_id in plans and u.reference_number not in numbers and u.status == "active"]
    names = {p.id: p.name for p in known.values()}
    return YearPreview(
        id=_keep(who, "year_change", good, {"missing": [str(u.id) for u in leaving]}, len(good)),
        moves=len(good),
        leaves=len(leaving),
        wrong=len(problems),
        problems=problems[:SHOWN],
        leaving=[
            Person(username=u.username, full_name=u.full_name, plan=names.get(u.plan_id) if u.plan_id else None)
            for u in leaving[:SHOWN]
        ],
        plans=plans,
    )


@router.post("/year-change/{operation_id}/apply")
def year_apply(operation_id: UUID, data: YearApply, who: Manager) -> Imported:
    operation, packed = _open(who, operation_id, "year_change")
    now = datetime.now(UTC)
    plans = {str(p.id): p for p in _plans(who).values()}
    rows = {r["id"]: r for r in packed["rows"]}
    missing = set(packed["missing"]) if data.disable_missing else set()
    query = select(User).where(User.id.in_([UUID(i) for i in [*rows, *missing]]), User.deleted_at.is_(None))
    before = {}
    for user in who.db.scalars(query.with_for_update()):
        before[str(user.id)] = people.snapshot(user)
        row = rows.get(str(user.id))
        if row is None:
            people.change(user, "disable", now)
            continue
        if row["plan"] in plans:
            people.change(user, "move", now, plan=plans[row["plan"]])
        if row["expires_at"]:
            people.change(user, "set_end", now, until=datetime.fromisoformat(row["expires_at"]))
    if not before:
        raise AppError("file_empty")
    who.db.flush()
    access.write_user_answers(who.db, [UUID(i) for i in before])
    access.check_connections(who.db, [UUID(i) for i in before])
    people.keep(who.db, who.tenant.id, who.admin.id, "year_change", before, into=operation)
    moved = len(set(before) & set(rows))
    changes = {"moved": {"from": None, "to": moved}, "disabled": {"from": None, "to": len(before) - moved}}
    record(who.db, who.actor, who.tenant.id, "user.year_change", "user", None, None, changes)
    assert operation.undo_until is not None  # set by keep()
    return Imported(id=operation.id, new=0, changed=len(before), undo_until=operation.undo_until, passwords=[])
