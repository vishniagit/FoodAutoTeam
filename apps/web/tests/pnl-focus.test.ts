import {afterEach,expect,it,vi} from 'vitest';
import {keepPnlInputVisible} from '../features/finance/pnlFocus';

const box=(top:number,bottom:number)=>({top,bottom,left:0,right:300,width:300,height:bottom-top,x:0,y:top,toJSON:()=>({})});
function element(tag:string,top:number,bottom:number,attributes:Record<string,string>={}){
 const el=document.createElement(tag);for(const [name,value] of Object.entries(attributes))el.setAttribute(name,value);
 vi.spyOn(el,'getBoundingClientRect').mockReturnValue(box(top,bottom));document.body.append(el);return el;
}
afterEach(()=>{document.body.replaceChildren();vi.restoreAllMocks();vi.unstubAllGlobals()});

it('moves a focused amount above the newly visible save bar and bottom navigation',()=>{
 vi.stubGlobal('visualViewport',{offsetTop:0,height:844});
 const scroll=vi.spyOn(window,'scrollBy').mockImplementation(()=>{});
 element('nav',772,844,{class:'fat-mobile'});element('div',628,772,{'aria-label':'Сохранение P&L'});
 const input=element('input',712,756) as HTMLInputElement;input.focus();
 keepPnlInputVisible(input);
 expect(scroll).toHaveBeenCalledWith({top:140,behavior:'instant'});
});

it('uses the software keyboard viewport and avoids moving an already visible input',()=>{
 vi.stubGlobal('visualViewport',{offsetTop:0,height:400});
 const scroll=vi.spyOn(window,'scrollBy').mockImplementation(()=>{});
 element('nav',328,400,{class:'fat-mobile'});element('div',176,320,{'aria-label':'Сохранение P&L'});
 const input=element('input',340,384) as HTMLInputElement;input.focus();keepPnlInputVisible(input);
 expect(scroll).toHaveBeenCalledWith({top:220,behavior:'instant'});
 scroll.mockClear();vi.mocked(input.getBoundingClientRect).mockReturnValue(box(100,144));keepPnlInputVisible(input);
 expect(scroll).not.toHaveBeenCalled();
});

it('ignores a stale callback after the user has focused another field',()=>{
 vi.stubGlobal('visualViewport',{offsetTop:0,height:400});
 const scroll=vi.spyOn(window,'scrollBy').mockImplementation(()=>{}),old=element('input',340,384) as HTMLInputElement;
 const next=element('input',100,144) as HTMLInputElement;next.focus();keepPnlInputVisible(old);
 expect(scroll).not.toHaveBeenCalled();expect(document.activeElement).toBe(next);
});
