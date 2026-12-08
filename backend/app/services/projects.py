import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


def create_project(db: Session, owner_id: uuid.UUID, data: ProjectCreate) -> Project:
    project = Project(owner_id=owner_id, **data.model_dump())
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def list_projects(
    db: Session, owner_id: uuid.UUID, include_archived: bool = False
) -> list[Project]:
    query = select(Project).where(Project.owner_id == owner_id)
    if not include_archived:
        query = query.where(Project.status != "archived")
    return list(db.execute(query.order_by(Project.updated_at.desc())).scalars())


def get_project(db: Session, owner_id: uuid.UUID, project_id: uuid.UUID) -> Project | None:
    """Returns None for projects that don't exist OR belong to someone else (no info leak)."""
    return db.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == owner_id)
    ).scalar_one_or_none()


def update_project(db: Session, project: Project, data: ProjectUpdate) -> Project:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.commit()
    db.refresh(project)
    return project


def delete_project(db: Session, project: Project) -> None:
    db.delete(project)
    db.commit()
