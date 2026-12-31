from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from psycopg.errors import UniqueViolation
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.knowledge.models import DocumentCategory, KnowledgeChunk, KnowledgeDocument
from app.modules.knowledge.processing import MAX_DOCUMENT_BYTES, read_document, split_document
from app.modules.knowledge.schemas import ChunkResponse, DocumentResponse, DocumentTitle, DocumentUpdate
from app.modules.logs.processing import redact
from app.modules.users.models import User, UserRole


router = APIRouter(prefix="/knowledge/documents", tags=["Knowledge base"])
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
Database = Annotated[Session, Depends(get_db)]


def find_document(db: Session, document_id: UUID) -> KnowledgeDocument:
    document = db.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.post("", response_model=DocumentResponse, status_code=201, max_body_size=MAX_DOCUMENT_BYTES + 65536)
def upload_document(
    title: Annotated[DocumentTitle, Form()],
    category: Annotated[DocumentCategory, Form()],
    file: Annotated[UploadFile, File(description="UTF-8 .txt or .md, up to 1 MiB")],
    user: Admin,
    db: Database,
    response: Response,
) -> DocumentResponse:
    filename, content = read_document(file)
    chunks = list(split_document(content))
    document = KnowledgeDocument(
        title=redact(title)[:200], category=category, filename=filename,
        uploaded_by_id=user.id, sha256=sha256(content.encode()).hexdigest(),
        chunk_count=len(chunks),
    )
    db.add(document)
    try:
        db.flush()
        db.execute(insert(KnowledgeChunk), [dict(chunk, document_id=document.id) for chunk in chunks])
        result = DocumentResponse.model_validate(document)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if isinstance(error.orig, UniqueViolation) and error.orig.diag.table_name == "knowledge_documents":
            raise HTTPException(status_code=409, detail="Document already exists") from error
        raise
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    user: Admin,
    db: Database,
    response: Response,
    category: DocumentCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[DocumentResponse]:
    query = select(KnowledgeDocument)
    if category is not None:
        query = query.where(KnowledgeDocument.category == category)
    documents = db.scalars(
        query.order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
        .offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [DocumentResponse.model_validate(document) for document in documents]


@router.get("/{document_id}", response_model=DocumentResponse)
def read_document_metadata(document_id: UUID, user: Admin, db: Database, response: Response) -> DocumentResponse:
    response.headers["Cache-Control"] = "no-store"
    return DocumentResponse.model_validate(find_document(db, document_id))


@router.get("/{document_id}/chunks", response_model=list[ChunkResponse])
def list_document_chunks(
    document_id: UUID,
    user: Admin,
    db: Database,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> list[ChunkResponse]:
    find_document(db, document_id)
    chunks = db.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.sequence).offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [ChunkResponse.model_validate(chunk) for chunk in chunks]


@router.patch("/{document_id}", response_model=DocumentResponse)
def update_document(
    document_id: UUID, data: DocumentUpdate, user: Admin, db: Database, response: Response
) -> DocumentResponse:
    document = find_document(db, document_id)
    if data.title is not None:
        document.title = redact(data.title)[:200]
    if data.category is not None:
        document.category = data.category
    db.flush()
    result = DocumentResponse.model_validate(document)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: UUID, user: Admin, db: Database) -> Response:
    document = find_document(db, document_id)
    db.delete(document)
    db.commit()
    return Response(status_code=204)
