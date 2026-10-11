"""Offline output contracts; these checks never invoke or assess a model."""
import hashlib,json
from decimal import Decimal
from pathlib import Path
from ..services.ai_policy import numbers_from_source

FIXTURE_PATH=Path(__file__).resolve().parents[3]/'prompts'/'contracts.json'
KEYWORDS={'type','properties','required','additionalProperties','items','enum','minLength','maxLength','minimum','maximum','minItems','maxItems'}


def fixtures():return json.loads(FIXTURE_PATH.read_text(encoding='utf-8'))


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def validate_schema(schema,depth=0):
    if not isinstance(schema,dict) or depth>4 or set(schema)-KEYWORDS:raise ValueError('Схема использует неподдерживаемые поля или глубину')
    kind=schema.get('type')
    if not isinstance(kind,str) or kind not in {'object','array','string','number','integer','boolean'}:raise ValueError('Укажите поддерживаемый тип JSON')
    if 'enum' in schema and (not isinstance(schema['enum'],list) or not 1<=len(schema['enum'])<=50):raise ValueError('Некорректный enum')
    if kind=='object':
        props=schema.get('properties',{});required=schema.get('required',[])
        if not isinstance(props,dict) or len(props)>30 or not all(isinstance(key,str) and 1<=len(key)<=80 for key in props) or not isinstance(required,list) or not all(isinstance(key,str) for key in required) or len(set(required))!=len(required) or not set(required)<=set(props) or schema.get('additionalProperties') is not False:raise ValueError('Объект должен ограничивать поля и запрещать дополнительные')
        for value in props.values():validate_schema(value,depth+1)
    if kind=='array':validate_schema(schema.get('items'),depth+1)
    for lower,upper in (('minLength','maxLength'),('minItems','maxItems')):
        if lower in schema and (type(schema[lower]) is not int or not 0<=schema[lower]<=20000):raise ValueError('Некорректная граница размера')
        if upper in schema and (type(schema[upper]) is not int or not 0<=schema[upper]<=20000):raise ValueError('Некорректная граница размера')
        if lower in schema and upper in schema and schema[lower]>schema[upper]:raise ValueError('Минимум превышает максимум')
    for key in ('minimum','maximum'):
        if key in schema and (type(schema[key]) not in (int,float) or not Decimal(str(schema[key])).is_finite()):raise ValueError('Некорректная числовая граница')
    if 'minimum' in schema and 'maximum' in schema and schema['minimum']>schema['maximum']:raise ValueError('Минимум превышает максимум')
    if 'enum' in schema:
        for value in schema['enum']:validate_output(value,{k:v for k,v in schema.items() if k!='enum'})
    return schema


def validate_output(value,schema,path='$'):
    kind=schema['type']
    types={'object':dict,'array':list,'string':str,'integer':int,'boolean':bool}
    if kind=='number':valid=type(value) in (int,float) and Decimal(str(value)).is_finite()
    else:valid=type(value) is types[kind]
    if not valid:raise ValueError(path+': неверный тип')
    if 'enum' in schema and value not in schema['enum']:raise ValueError(path+': значение вне enum')
    if kind=='object':
        if set(value)-set(schema.get('properties',{})) or not set(schema.get('required',[]))<=set(value):raise ValueError(path+': поля не соответствуют схеме')
        for key,item in value.items():validate_output(item,schema['properties'][key],path+'.'+key)
    if kind=='array':
        if len(value)<schema.get('minItems',0) or len(value)>schema.get('maxItems',10000):raise ValueError(path+': размер массива')
        for item in value:validate_output(item,schema['items'],path+'[]')
    if kind=='string' and not schema.get('minLength',0)<=len(value)<=schema.get('maxLength',20000):raise ValueError(path+': длина строки')
    if kind in {'number','integer'} and not schema.get('minimum',value)<=value<=schema.get('maximum',value):raise ValueError(path+': числовая граница')
    return True


def grounded(output,case,task):
    allowed={Decimal(str(number)) for number in case.get('allowed_numbers',[])}
    def check(value):
        if isinstance(value,dict):
            for child in value.values():check(child)
        elif isinstance(value,list):
            for child in value:check(child)
        elif type(value) in (int,float):
            if Decimal(str(value)) not in allowed:raise ValueError('Число отсутствует в источнике')
        elif isinstance(value,str):numbers_from_source(value,allowed)
    if task!='review_tagging':check(output)
    if task=='seo_attributes':
        text=json.dumps(output,ensure_ascii=False).casefold()
        if any(term in text for term in ('без аллергенов','лечит','100% безопасно')):raise ValueError('Неподтверждённое утверждение')
    if 'expected' in case and output!=case['expected']:raise ValueError('Синтетический эталон не совпадает')


def evaluate(task,schema,provided=None):
    suite=fixtures()[task];provided=provided or {}
    unknown=set(provided)-{case['id'] for case in suite['cases']}
    if unknown:raise ValueError('Неизвестные идентификаторы тестовых примеров')
    results=[]
    for case in suite['cases']:
        output=provided.get(case['id'],case['output']);valid=True;reason=None
        try:validate_output(output,schema);grounded(output,case,task)
        except (ValueError,KeyError,TypeError) as error:valid=False;reason=str(error)
        passed=valid==case['expect_valid']
        results.append({'id':case['id'],'passed':passed,'expected_valid':case['expect_valid'],'observed_valid':valid,'reason':reason})
    passed=sum(r['passed'] for r in results)
    return {'passed':passed==len(results),'cases_total':len(results),'cases_passed':passed,
        'contract_pass_rate':str(Decimal(passed)/len(results)), 'production_accuracy':None,
        'mode':'offline_provided_synthetic_outputs','provider_called':False},results,digest(suite)


def model_fingerprint(db,tenant,task,data_class):
    from .ai_gateway import config_fingerprint
    return config_fingerprint(db,tenant,task,data_class)


def bounded_json(value,max_bytes):
    def walk(item,depth=0):
        if depth>12:raise ValueError('JSON слишком глубоко вложен')
        if isinstance(item,dict):
            if len(item)>100:raise ValueError('Слишком много полей JSON')
            for child in item.values():walk(child,depth+1)
        elif isinstance(item,list):
            if len(item)>100:raise ValueError('Слишком большой массив JSON')
            for child in item:walk(child,depth+1)
    walk(value)
    if len(json.dumps(value,ensure_ascii=False,allow_nan=False))>max_bytes:raise ValueError('JSON слишком велик')
