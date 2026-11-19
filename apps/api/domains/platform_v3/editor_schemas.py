"""Bounded, portable editor documents. Images are tenant-owned asset references."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Format = Literal['wb', 'ozon_square', 'ozon_portrait', 'ym']
FORMATS = {'wb': (900, 1200), 'ozon_square': (1000, 1000), 'ozon_portrait': (900, 1200), 'ym': (900, 1200)}
MAX_IMAGE_BYTES = 10_000_000


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class EditorLayer(Strict):
    id: str = Field(min_length=1, max_length=80)
    kind: Literal['photo', 'text', 'shape', 'badge', 'icon']
    name: str = Field(min_length=1, max_length=100)
    x: float = Field(ge=-2000, le=4000)
    y: float = Field(ge=-2000, le=4000)
    width: float = Field(ge=1, le=4000)
    height: float = Field(ge=1, le=4000)
    rotation: float = Field(default=0, ge=-360, le=360)
    opacity: float = Field(default=1, ge=0, le=1)
    visible: bool = True
    locked: bool = False
    fill: str = Field(default='#20392c', pattern=r'^#[a-fA-F0-9]{6}$')
    text: str = Field(default='', max_length=800)
    font_size: float = Field(default=32, ge=8, le=300)
    asset_id: str | None = Field(default=None, min_length=1, max_length=100)
    shape: Literal['rect', 'ellipse', 'triangle'] = 'rect'

    @model_validator(mode='after')
    def image_reference(self):
        if (self.kind == 'photo') != (self.asset_id is not None):
            raise ValueError('Фото должно ссылаться на сохранённый ресурс')
        return self


class EditorDocument(Strict):
    schema_version: Literal[1] = 1
    format: Format = 'wb'
    background: str = Field(default='#edf3eb', pattern=r'^#[a-fA-F0-9]{6}$')
    template: Literal['benefits', 'nutrition', 'sugar', 'dimensions', 'comparison', 'review'] = 'benefits'
    layers: list[EditorLayer] = Field(max_length=60)

    @model_validator(mode='after')
    def unique_layers(self):
        if len({layer.id for layer in self.layers}) != len(self.layers):
            raise ValueError('Повтор идентификатора слоя')
        return self


class SaveProject(Strict):
    sku_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    brief: str = Field(default='', max_length=4000)
    version: int = Field(default=0, ge=0)
    document: EditorDocument
    preview: str = Field(max_length=13_400_000)


class AssetUpload(Strict):
    sku_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=2, max_length=200)
    rights: str = Field(min_length=3, max_length=2000)
    image: str = Field(max_length=13_400_000)


class PublicationView(Strict):
    id: str
    url: str | None
    status: Literal['published', 'revoked']
    sha256: str
    published_at: str
    revoked_at: str | None


class PublicationConsent(Strict):
    confirmed: Literal[True]


class AssetView(Strict):
    id: str
    name: str
    kind: str
    width: int
    height: int
    bytes: int
    image_url: str
    created_at: str | None = None
    format: Format | None = None
    encoding: Literal['png', 'jpeg'] | None = None
    publication: PublicationView | None = None
    publication_enabled: bool = False


class VersionView(Strict):
    id: str
    version: int
    title: str
    created_at: str
    preview_url: str | None


class CommentView(Strict):
    id: str
    author: str
    text: str
    created_at: str


class ProjectView(Strict):
    id: str
    sku_id: str
    title: str
    brief: str
    version: int
    document: EditorDocument
    preview_url: str
    versions: list[VersionView]
    comments: list[CommentView]


class ProjectSummary(Strict):
    id: str
    title: str
    version: int
    preview_url: str


class EditorWorkspace(Strict):
    projects: list[ProjectSummary]
    assets: list[AssetView]
    can_write: bool
    can_generate: bool
    runner_ready: bool


class Restore(Strict):
    version: int = Field(ge=1)
    revision_id: str = Field(min_length=1, max_length=100)


class EditorCommentInput(Strict):
    text: str = Field(min_length=1, max_length=2000)


class ExportImage(Strict):
    version: int = Field(ge=1)
    format: Format
    encoding: Literal['png', 'jpeg']
    quality: float = Field(ge=0.65, le=1)
    image: str = Field(max_length=13_400_000)


class ImageRequest(Strict):
    version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120)


class ImageJob(Strict):
    id: str
    status: str
    position: int | None
    progress: Literal['queued', 'generating', 'done', 'failed']
    asset_id: str | None
    error: str | None


class StudioImageRequest(Strict):
    sku_id: str = Field(min_length=1, max_length=100)
    mode: Literal['create', 'edit'] = 'create'
    prompt: str = Field(min_length=3, max_length=1600)
    card_kind: Literal['hero', 'features', 'lifestyle'] = 'hero'
    keep_logo: bool = False
    source_asset_id: str | None = Field(default=None, min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=8, max_length=120)

    @model_validator(mode='after')
    def valid_prompt(self):
        self.prompt = self.prompt.strip()
        if len(self.prompt) < 3:
            raise ValueError('Опишите изображение: минимум 3 символа')
        if self.mode == 'edit' and not self.source_asset_id:
            raise ValueError('Выберите исходное фото для изменения')
        return self


class StudioStatus(Strict):
    can_write: bool
    runner_ready: bool
    reason: str | None


class StudioImageJob(Strict):
    id: str
    sku_id: str
    status: Literal['queued', 'running', 'done', 'failed']
    message: str
    asset_id: str | None
    image_url: str | None
    error: str | None
    # E26: the tenant-wide gallery and queue show the product, time, settings and save state.
    sku_code: str | None = None
    sku_name: str | None = None
    created_at: str | None = None
    card_kind: Literal['hero', 'features', 'lifestyle'] | None = None
    prompt: str | None = None
    saved: bool = False


class StudioHistory(Strict):
    items: list[StudioImageJob]
    reason: str | None


class RecentProject(Strict):
    id: str
    sku_id: str
    sku_code: str
    sku_name: str
    photo_url: str | None
    title: str
    template: str
    updated_at: str
    updated_by_name: str | None
    revision: int
    preview_asset_id: str | None
    publication_status: Literal['draft', 'exported', 'published', 'revoked']


class ProjectPage(Strict):
    items: list[RecentProject]
    next_cursor: str | None
    reason: str | None


class EditorProduct(Strict):
    id: str
    code: str
    name: str
    photo_url: str | None
    # E26 picker status: images saved to the product and the latest AI card generation.
    category: str | None = None
    images: int = 0
    last_image_at: str | None = None


class EditorProducts(Strict):
    items: list[EditorProduct]
    next_cursor: str | None
    reason: str | None
    categories: list[str] = []
