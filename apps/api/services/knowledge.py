"""Tenant and role-filtered manual plaintext retrieval, without model or network."""
from ..security import effective_roles
import hashlib,json,re
from ..models import now


def content_hash(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def can_read(user,roles):return bool(effective_roles(user)&set(roles))


def tokens(text):return re.findall(r'[^\W_]{2,}',text.casefold().replace('ё','е'),re.UNICODE)


def flags(document,version):
    today=now().date()
    return {'archived':document.archived,'stale':today>version.review_on,'upcoming':today<version.effective_from,
        'current':document.current_version_id==version.id}


def excerpt(text,terms,max_length=360):
    normalized=text.casefold().replace('ё','е')
    locations=[normalized.find(term) for term in terms if term in normalized]
    start=max(0,min(locations,default=0)-90)
    end=min(len(text),start+max_length)
    return {'text':text[start:end],'start':start,'end':end,'truncated_before':start>0,'truncated_after':end<len(text)}


def search(rows,query,limit,include_stale=True):
    terms=sorted(set(tokens(query)));results=[]
    for document,version in rows:
        state=flags(document,version)
        if state['archived'] or state['upcoming'] or (state['stale'] and not include_stale):continue
        for section in version.sections:
            title=tokens(section['title']);body=tokens(section['text']);doc=tokens(version.title)
            matched=[term for term in terms if term in title or term in body or term in doc]
            if not matched:continue
            score=sum(5*title.count(term)+2*doc.count(term)+min(body.count(term),20) for term in matched)
            score+=10*len(matched)+(20 if len(matched)==len(terms) else 0)
            results.append({'document_id':document.id,'document_code':document.code,'document_title':version.title,
                'version_id':version.id,'revision':version.revision,'section_key':section['key'],'section_title':section['title'],
                'excerpt':excerpt(section['text'],terms),'content_hash':version.content_hash,'owner':version.owner,
                'source_ref':version.source_ref,'effective_from':version.effective_from,'review_on':version.review_on,
                'score':score,'matched_terms':matched,**state,
                'citation':{'document_id':document.id,'version_id':version.id,'section_key':section['key'],
                    'detail_path':f'/knowledge/{document.id}/versions/{version.id}'}})
    results.sort(key=lambda item:(-item['score'],item['document_code'],item['section_key'],item['version_id']))
    return results[:limit]
