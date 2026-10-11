"""Internal four-panel carton prototype, physical vector primitives in millimetres.

This is not a factory dieline, CMYK separation or a GS1 assignment/verification.
EAN dimensions use nominal X=.33 mm, 11X/7X quiet zones; source:
https://www.gs1.org/node/35992 and https://ref.gs1.org/guidelines/2d-in-retail/1.0.0/
"""
from decimal import Decimal
from html import escape
import re
import textwrap
import threading
from fastapi import HTTPException

D=Decimal
L=('0001101','0011001','0010011','0111101','0100011','0110001','0101111','0111011','0110111','0001011')
G=('0100111','0110011','0011011','0100001','0011101','0111001','0000101','0010001','0001001','0010111')
PARITY=('LLLLLL','LLGLGG','LLGGLG','LLGGGL','LGLLGG','LGGLLG','LGGGLL','LGLGLG','LGLGGL','LGGLGL')


def ean13(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{13}',value):raise HTTPException(422,'Нужен существующий EAN-13 из каталога')
    if (-sum(int(d)*(1 if i%2==0 else 3) for i,d in enumerate(value[:12])))%10!=int(value[-1]):raise HTTPException(422,'Неверная контрольная цифра EAN-13 в каталоге')
    left=''.join((L if parity=='L' else G)[int(digit)] for parity,digit in zip(PARITY[int(value[0])],value[1:7]))
    right=''.join(''.join('1' if bit=='0' else '0' for bit in L[int(digit)]) for digit in value[7:])
    return '101'+left+'01010'+right+'101'


def xml_text(value):
    text=str(value)
    if any(not(ord(c) in (9,10,13) or 0x20<=ord(c)<=0xd7ff or 0xe000<=ord(c)<=0xfffd or 0x10000<=ord(c)<=0x10ffff) for c in text):raise HTTPException(422,'Источник содержит недопустимые управляющие символы')
    return text


def geometry(snapshot,width,depth,height,glue,flap,bleed,safe,sheet_width,sheet_height):
    width,depth,height,glue,flap,bleed,safe,sheet_width,sheet_height=map(D,(width,depth,height,glue,flap,bleed,safe,sheet_width,sheet_height))
    if not all(value.is_finite() for value in (width,depth,height,glue,flap,bleed,safe,sheet_width,sheet_height)):raise HTTPException(422,'Размеры должны быть конечными числами')
    if min(width,depth,height)<=2*safe or flap>min(width,depth) or glue<=0 or bleed<0 or safe<=0:raise HTTPException(422,'Панели, клапан или безопасные зоны не помещаются')
    total_width=glue+2*(width+depth)+2*bleed;total_height=height+2*flap+2*bleed
    if total_width>sheet_width or total_height>sheet_height:raise HTTPException(422,'Развёртка с вылетами не помещается на заданный лист без поворота')
    y=bleed+flap;x=bleed+glue;panels=[]
    for name,size in [('front',width),('side_right',depth),('back',width),('side_left',depth)]:
        panels.append({'name':name,'x':x,'y':y,'width':size,'height':height,'safe':{'x':x+safe,'y':y+safe,'width':size-2*safe,'height':height-2*safe}});x+=size
    rects=[];texts=[];folds=[];cuts=[]
    def text(x,y,value,size=D('2.5')):texts.append({'x':x,'y':y,'text':xml_text(value),'size':size})
    def paragraph(panel,values,available):
        region=panel['safe'];font=D('2.5');step=D('3.8');limit=int(region['width']/(font*D('.85')));lines=[]
        if limit<4:raise HTTPException(422,'Безопасная зона слишком узкая для текста')
        for value in values:lines.extend(textwrap.wrap(xml_text(value),width=limit,break_long_words=True,break_on_hyphens=False) or [''])
        if D(len(lines))*step>available:raise HTTPException(422,'Сведения не помещаются на панели: увеличьте коробку; текст не сокращается')
        for i,line in enumerate(lines):text(region['x'],region['y']+(i+1)*step,line,font)
    # Separate rectangular flaps are a prototype; millimetre vectors, no manufacturing tolerances.
    cuts.append([(bleed,y),(bleed+glue,y),(bleed+glue,bleed),(total_width-bleed,bleed),(total_width-bleed,total_height-bleed),(bleed+glue,total_height-bleed),(bleed+glue,y+height),(bleed,y+height),(bleed,y)])
    for panel in panels:
        px=panel['x'];pw=panel['width'];folds.extend([((px,y),(px,y+height)),((px,y),(px+pw,y)),((px,y+height),(px+pw,y+height))])
        if panel is not panels[0]:cuts.extend([[(px,bleed),(px,y)],[(px,y+height),(px,total_height-bleed)]])
    sku,facts=snapshot['sku'],snapshot['food'];value=lambda key:str(facts[key]) if facts[key] is not None else 'НЕ УКАЗАНО'
    front=panels[0];paragraph(front,['ЧЕРНОВИК · НЕ ДЛЯ ПЕЧАТИ',sku['name'],'Бренд: '+(sku['brand'] or 'не указан'),'Масса нетто: '+value('net_weight_g')+' г','SKU v'+str(sku['version'])+' / сведения v'+str(facts['version'])],front['safe']['height']-D('36'))
    allergens='НЕ ПРОВЕРЕНО' if facts['allergens'] is None else ', '.join(facts['allergens']) or 'отсутствуют (проверено)'
    paragraph(panels[2],['Состав: '+value('ingredients'),'Аллергены: '+allergens,'На 100 г: '+value('energy_kcal')+' ккал; белки '+value('protein_g')+' г; жиры '+value('fat_g')+' г; углеводы '+value('carbs_g')+' г.','Срок годности: '+value('shelf_life_days')+' дней.','Хранение: '+value('storage'),'Изготовитель: '+value('manufacturer_name'),'Адрес: '+value('manufacturer_address'),'Дата изготовления и партия: заполняются при производстве.'],panels[2]['safe']['height'])
    paragraph(panels[3],['Внутренний прототип коробки','Код: '+sku['code'],'Сведения '+('подтверждены технически' if facts['technical_complete'] else 'неполные / не подтверждены'),'Производственная и юридическая проверка отдельно.'],panels[3]['safe']['height'])
    side=panels[1]['safe'];slot=D('22')
    if min(side['width'],side['height'])<slot+D('12'):raise HTTPException(422,'Боковая панель слишком мала для резервной зоны DataMatrix')
    rects.append({'x':side['x'],'y':side['y']+D('12'),'width':slot,'height':slot,'fill':False,'kind':'datamatrix_placeholder'})
    text(side['x'],side['y']+D('5'),'Место DataMatrix');text(side['x'],side['y']+D('9'),'Код не назначен')
    barcode=None
    if sku['ean']:
        bits=ean13(sku['ean']);module=D('.33');full=module*113
        if front['safe']['width']<full or front['safe']['height']<D('36'):raise HTTPException(422,'EAN-13 с тихими зонами не помещается в безопасную зону')
        bx=front['safe']['x'];by=y+height-safe-D('30');guard={0,1,2,45,46,47,48,49,92,93,94}
        for i,bit in enumerate(bits):
            if bit=='1':rects.append({'x':bx+module*(11+i),'y':by,'width':module,'height':D('22.85')+(D('1.65') if i in guard else 0),'fill':True,'kind':'ean_bar'})
        text(bx,by+D('29'),sku['ean']);barcode={'value':sku['ean'],'bits':bits,'module_mm':str(module),'quiet_left_modules':11,'quiet_right_modules':7,'width_mm':str(full)}
    else:text(front['safe']['x'],y+height-safe-D('5'),'EAN не задан в каталоге')
    return {'width':total_width,'height':total_height,'panels':panels,'glue_tab':{'x':bleed,'y':y,'width':glue,'height':height},'flaps':[{'panel':panel['name'],'side':side,'x':panel['x'],'y':fy,'width':panel['width'],'height':flap} for panel in panels for side,fy in [('top',bleed),('bottom',y+height)]],'cuts':cuts,'folds':folds,'rects':rects,'texts':texts,'bleed':bleed,'safe':safe,'barcode':barcode}


def svg(drawing):
    w,h=drawing['width'],drawing['height'];parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}"><title>Внутренний прототип коробки</title><rect width="{w}" height="{h}" fill="white"/>']
    for panel in drawing['panels']:
        r=panel['safe'];parts.append(f'<rect x="{r["x"]}" y="{r["y"]}" width="{r["width"]}" height="{r["height"]}" fill="none" stroke="#9ca3af" stroke-width=".15" stroke-dasharray="1 1"/>')
    for points in drawing['cuts']:parts.append('<polyline points="'+' '.join(f'{x},{y}' for x,y in points)+'" fill="none" stroke="#dc2626" stroke-width=".25"/>')
    for (x1,y1),(x2,y2) in drawing['folds']:parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#2563eb" stroke-width=".2" stroke-dasharray="2 1"/>')
    for r in drawing['rects']:parts.append(f'<rect x="{r["x"]}" y="{r["y"]}" width="{r["width"]}" height="{r["height"]}" fill="'+('black' if r['fill'] else 'none')+'" stroke="'+('none' if r['fill'] else 'black')+'" stroke-width=".1"/>')
    for t in drawing['texts']:parts.append(f'<text x="{t["x"]}" y="{t["y"]}" font-family="sans-serif" font-size="{t["size"]}">{escape(t["text"])}</text>')
    return ''.join(parts)+'</svg>'


# Fixed repository asset, never a caller-provided font/path. A portable licensed
# font is required so Cyrillic does not silently become replacement glyphs.
def pdf(drawing):
    from pathlib import Path
    from io import BytesIO
    try:
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.units import mm
    except ImportError:
        raise HTTPException(503,'Экспорт PDF требует установленного ReportLab') from None
    font_path=Path(__file__).resolve().parents[3]/'assets'/'fonts'/'NotoSans-Regular.ttf'
    if not font_path.is_file():raise HTTPException(503,'Не установлен переносимый шрифт PDF с кириллицей')
    # Registration mutates ReportLab's process-global font registry.
    with _FONT_LOCK:
        if 'SlimTeamNoto' not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont('SlimTeamNoto',str(font_path)))
    font=pdfmetrics.getFont('SlimTeamNoto')
    if any(ord(char) not in font.face.charToGlyph for t in drawing['texts'] for char in t['text']):raise HTTPException(422,'Шрифт PDF не содержит все символы источника; сведения не заменяются')
    for t in drawing['texts']:
        panel=next((p for p in drawing['panels'] if p['safe']['x']<=t['x']<p['safe']['x']+p['safe']['width']),None)
        if panel and Decimal(str(pdfmetrics.stringWidth(t['text'],'SlimTeamNoto',float(t['size']))))>panel['safe']['width']:raise HTTPException(422,'Текст не помещается в PDF при фактических метриках шрифта')
    output=BytesIO();w,h=float(drawing['width']),float(drawing['height'])
    canvas=Canvas(output,pagesize=(w*mm,h*mm),invariant=1,pageCompression=1)
    canvas.setTitle('Slim Team internal carton draft');canvas.setAuthor('Slim Team');canvas.scale(mm,mm)
    def rect(r,stroke,fill):canvas.rect(float(r['x']),h-float(r['y'])-float(r['height']),float(r['width']),float(r['height']),stroke=stroke,fill=fill)
    canvas.setStrokeColorRGB(.61,.64,.69);canvas.setLineWidth(.15);canvas.setDash(1,1)
    for panel in drawing['panels']:rect(panel['safe'],1,0)
    canvas.setDash();canvas.setLineWidth(.25);canvas.setStrokeColorRGB(.86,.15,.15)
    for points in drawing['cuts']:
        path=canvas.beginPath();path.moveTo(float(points[0][0]),h-float(points[0][1]))
        for x,y in points[1:]:path.lineTo(float(x),h-float(y))
        canvas.drawPath(path,stroke=1,fill=0)
    canvas.setStrokeColorRGB(.15,.39,.92);canvas.setLineWidth(.2);canvas.setDash(2,1)
    for (x1,y1),(x2,y2) in drawing['folds']:canvas.line(float(x1),h-float(y1),float(x2),h-float(y2))
    canvas.setDash();canvas.setFillColorRGB(0,0,0);canvas.setStrokeColorRGB(0,0,0);canvas.setLineWidth(.1)
    for r in drawing['rects']:rect(r,0 if r['fill'] else 1,1 if r['fill'] else 0)
    for t in drawing['texts']:
        canvas.setFont('SlimTeamNoto',float(t['size']));canvas.drawString(float(t['x']),h-float(t['y']),t['text'])
    canvas.showPage();canvas.save();return output.getvalue()


_FONT_LOCK=threading.Lock()
