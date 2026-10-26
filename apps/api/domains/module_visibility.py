"""Team-wide presentation settings. Business permissions and workers are independent."""
import re
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..module_visibility_models import ModuleVisibility
from ..security import actor, db_session, require
from ..services.audit import log

router = APIRouter(prefix='/v2/settings/modules', tags=['settings'])
PROTECTED = {'workspace:home', 'workspace:settings', 'page:/', 'page:/settings', 'page:/settings/modules'}
MODULE_ID = re.compile(r'(?:workspace:[a-z][a-z0-9-]*|tool:[a-z][a-z0-9-]*|page:/[^\s#]*)\Z')


class ModuleSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0, strict=True)
    hidden_modules: list[str] = Field(default_factory=list, max_length=1024)

    @model_validator(mode='after')
    def valid(self):
        for key in self.hidden_modules:
            if len(key) > 240 or not MODULE_ID.fullmatch(key):
                raise ValueError('Некорректный идентификатор модуля')
            if key in PROTECTED:
                raise ValueError('Главную, вход в настройки и управление модулями нельзя скрыть')
        self.hidden_modules = sorted(set(self.hidden_modules))
        return self


@router.get('', response_model=ModuleSettings)
def get_modules(response: Response, user=Depends(actor), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = db.scalar(select(ModuleVisibility).where(ModuleVisibility.tenant_id == user['tenant_id']))
    return ModuleSettings(version=row.version, hidden_modules=row.hidden_modules) if row else ModuleSettings(version=0)


@router.put('', response_model=ModuleSettings)
def save_modules(body: ModuleSettings, response: Response,
                 user=Depends(require('team.write')), db=Depends(db_session)):
    tenant = user['tenant_id']
    row = db.scalar(select(ModuleVisibility).where(ModuleVisibility.tenant_id == tenant))
    if row is None:
        if body.version != 0:
            raise HTTPException(409, 'Настройки модулей изменились; загрузите актуальную версию')
        row = ModuleVisibility(tenant_id=tenant, version=1, hidden_modules=body.hidden_modules)
        db.add(row)
    else:
        changed = db.execute(update(ModuleVisibility).where(
            ModuleVisibility.tenant_id == tenant, ModuleVisibility.version == body.version
        ).values(hidden_modules=body.hidden_modules, version=body.version+1),
            execution_options={'synchronize_session': False})
        if not changed.rowcount:
            raise HTTPException(409, 'Настройки модулей изменились; загрузите актуальную версию')
    log(db, user, 'modules.visibility_updated', {'version': body.version+1,
        'hidden_modules': body.hidden_modules, 'title': 'Видимость модулей'})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Настройки модулей уже сохранены; загрузите актуальную версию')
    db.refresh(row)
    response.headers['Cache-Control'] = 'no-store'
    return ModuleSettings(version=row.version, hidden_modules=row.hidden_modules)
