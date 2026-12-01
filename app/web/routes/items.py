"""CRUD de eventos, rotinas e tarefas — mesma forma para os três recursos.

Sem `from __future__ import annotations` aqui: o FastAPI precisa do tipo real do schema
em tempo de execução para ler o corpo da requisição.
"""

from fastapi import APIRouter, HTTPException, Response

from ...core.models import Event, Routine, Task
from ...infra import db
from ..schemas import EventIn, RoutineIn, TaskIn

router = APIRouter(prefix="/api", tags=["cadastros"])

RESOURCES = {
    "events": (EventIn, Event),
    "routines": (RoutineIn, Routine),
    "tasks": (TaskIn, Task),
}


def _register(table: str, schema, model) -> None:
    @router.get(f"/{table}", name=f"list_{table}")
    def list_items():
        return db.list_(table)

    @router.post(f"/{table}", status_code=201, name=f"create_{table}")
    def create_item(body: schema):  # type: ignore[valid-type]
        return db.insert(table, model(**body.model_dump()))

    @router.put(f"/{table}/{{item_id}}", name=f"update_{table}")
    def update_item(item_id: int, body: schema):  # type: ignore[valid-type]
        if not any(o.id == item_id for o in db.list_(table)):
            raise HTTPException(404, "não encontrado")
        return db.update(table, item_id, model(**body.model_dump()))

    @router.delete(f"/{table}/{{item_id}}", status_code=204, name=f"delete_{table}")
    def delete_item(item_id: int):
        db.delete(table, item_id)
        return Response(status_code=204)


for _table, (_schema, _model) in RESOURCES.items():
    _register(_table, _schema, _model)
