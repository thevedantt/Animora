"""The user's knowledge base: documents research can read and cite (project setting use_library)."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.projects import _read_limited
from app.db.session import get_db
from app.models.library import LibraryDoc
from app.models.user import User
from app.services import library, limits, sources

router = APIRouter(prefix="/library", tags=["library"])


class DocRead(BaseModel):
    id: uuid.UUID
    title: str
    origin: str
    chars: int
    created_at: datetime


class UrlIn(BaseModel):
    url: str = Field(min_length=4, max_length=2000)


class TextIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=sources.MIN_SOURCE_CHARS, max_length=sources.MAX_SOURCE_CHARS)


class Hit(BaseModel):
    doc: str
    text: str


def _add(db: Session, user: User, title: str, origin: str, body: str) -> LibraryDoc:
    try:
        return library.add(db, user.id, title, origin, body)
    except library.LibraryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=list[DocRead])
def list_docs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(LibraryDoc).where(LibraryDoc.owner_id == user.id).order_by(LibraryDoc.created_at.desc())).all()


@router.post("/pdf", response_model=DocRead, status_code=201)
async def add_pdf(request: Request, filename: str = Query(default="document.pdf", max_length=200),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Send the PDF itself as the request body (Content-Type: application/pdf)."""
    await run_in_threadpool(limits.hit, db, user.id, "source")
    data = await _read_limited(request, sources.MAX_PDF_BYTES)
    try:
        title, body = await run_in_threadpool(sources.pdf_text, data, filename)
    except sources.SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await run_in_threadpool(_add, db, user, title, filename, body)


@router.post("/url", response_model=DocRead, status_code=201)
def add_url(data: UrlIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limits.hit(db, user.id, "source")
    try:
        title, body = sources.url_text(data.url)
    except sources.SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _add(db, user, title, data.url.strip(), body)


@router.post("/text", response_model=DocRead, status_code=201)
def add_text(data: TextIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limits.hit(db, user.id, "source")
    return _add(db, user, data.title.strip(), "pasted text", data.text)


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_doc(doc_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    doc = db.get(LibraryDoc, doc_id)
    if doc is None or doc.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found")
    db.delete(doc)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/search", response_model=list[Hit])
def search(q: str = Query(min_length=2, max_length=300), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Try the search the research step will run."""
    limits.hit(db, user.id, "library_search")
    try:
        return [Hit(doc=d.title, text=c.text) for c, d in library.search(db, user.id, q)]
    except library.LibraryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
