import {render} from '@testing-library/react';
import {expect,it} from 'vitest';
import {useTabScroll} from '../ui/useTabScroll';

function Row(){const {ref}=useTabScroll('x');return <nav ref={ref}><a href="/a">A</a><a href="/b" aria-current="page">B</a></nav>;}
it('scrolls the row so the current tab is in view, measured against the row itself',()=>{
 const rect=(left:number,width:number)=>({left,right:left+width,width,top:0,bottom:20,height:20,x:left,y:0,toJSON(){return this;}}) as DOMRect;
 const proto=HTMLElement.prototype,original=proto.getBoundingClientRect;
 proto.getBoundingClientRect=function(this:HTMLElement){return this.tagName==='NAV'?rect(300,200):this.getAttribute('aria-current')?rect(600,80):rect(300,80);};
 try{const {container}=render(<Row/>);expect(container.querySelector('nav')!.scrollLeft).toBe(180);}
 finally{proto.getBoundingClientRect=original;}
});
