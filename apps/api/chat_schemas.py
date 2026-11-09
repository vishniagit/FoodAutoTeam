from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .services.attachments import MAX_ENCODED


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class CreateChat(Strict):
    title: str = Field(min_length=2, max_length=160)
    member_ids: list[str] = Field(default_factory=list, max_length=100)
    request_key: UUID


class EditChat(Strict):
    version: int = Field(ge=1)
    title: str = Field(min_length=2, max_length=160)
    member_ids: list[str] = Field(min_length=1, max_length=100)
    owner_id: str
    archived: bool


class SendMessage(Strict):
    text: str = Field(default='', max_length=4000)
    reply_to_id: str | None = Field(None, max_length=64)
    file_ids: list[str] = Field(default_factory=list, max_length=5)
    request_key: UUID

    @model_validator(mode='after')
    def content(self):
        if not self.text and not self.file_ids: raise ValueError('Напишите сообщение или добавьте файл')
        if len(self.file_ids) != len(set(self.file_ids)): raise ValueError('Файл повторяется')
        return self


class EditMessage(Strict):
    version: int = Field(ge=1)
    action: Literal['edit', 'delete']
    text: str = Field(default='', max_length=4000)


class ReadChat(Strict):
    last_message_seq: int = Field(ge=1, strict=True)


class MuteChat(Strict):
    muted: bool


class UploadFile(Strict):
    file_name: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(min_length=3, max_length=120)
    content_base64: str = Field(min_length=1, max_length=MAX_ENCODED)
    request_key: UUID


class MessageTask(Strict):
    message_version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=200)
    assignee_id: str
    role: str
    due_on: date
    priority: Literal['normal', 'high'] = 'normal'
    file_ids: list[str] = Field(default_factory=list, max_length=5)
    request_key: UUID

    @model_validator(mode='after')
    def unique_files(self):
        if len(set(self.file_ids)) != len(self.file_ids): raise ValueError('Файл повторяется')
        return self
