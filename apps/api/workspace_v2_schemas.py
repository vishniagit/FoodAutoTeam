"""Public read contracts used by OpenAPI and the web type generator."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

class ChannelView(BaseModel):
    units:int|None
    returns:int|None
    revenue:str|None=None
    stock:int|None
    sales_complete:bool
    stock_fresh:bool=False
    unit_factor_confirmed:bool=True

class AccountChannelView(BaseModel):
    account_id:str
    account:str
    provider:str
    units:int|None
    returns:int|None
    stock:int|None
    sales_complete:bool
    stock_fresh:bool
    unit_factor_confirmed:bool=True

class ProductView(BaseModel):
    model_config=ConfigDict(extra='allow')
    id:str
    code:str
    name:str
    category:str
    brand:str
    ean:str|None
    status:str
    version:int
    photo_url:str|None
    is_bundle:bool
    units:int|None
    returns:int|None
    revenue:str|None=None
    stock:int|None
    stock_complete:bool
    days_stock:str|None
    sales_complete:bool
    unit_factor_confirmed:bool
    updated_at:datetime|None
    channels:dict[str,ChannelView]
    account_channels:dict[str,AccountChannelView]=Field(default_factory=dict)
    cost:str|None=None
    price:str|None=None
    margin:str|None=None

class ProductPage(BaseModel):
    items:list[ProductView]
    total:int
    offset:int
    limit:int
    since:str
    until:str
