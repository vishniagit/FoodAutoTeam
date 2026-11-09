import {act,cleanup,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {useShellMetrics,useViewportPanel} from '../ui/useShellMetrics';

class Viewport extends EventTarget {height=900;offsetTop=0;scale=1}
const observers:Observer[]=[];
class Observer {
 targets:Element[]=[];
 disconnect=vi.fn();
 constructor(private callback:ResizeObserverCallback){observers.push(this)}
 observe(target:Element){this.targets.push(target)}
 emit(){this.callback([],this as unknown as ResizeObserver)}
}
let visible:Viewport;
const viewportDescriptor=Object.getOwnPropertyDescriptor(window,'visualViewport');
const heightDescriptor=Object.getOwnPropertyDescriptor(window,'innerHeight');
beforeEach(()=>{
 observers.length=0;visible=new Viewport();
 vi.stubGlobal('ResizeObserver',Observer);
 Object.defineProperty(window,'visualViewport',{configurable:true,value:visible});
 Object.defineProperty(window,'innerHeight',{configurable:true,value:900});
 vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
  const top=Number(this.dataset.top??0),height=Number(this.dataset.height??0);
  return {top,height,bottom:top+height,x:0,y:top,left:0,right:0,width:0,toJSON:()=>({})};
 });
});
afterEach(()=>{
 cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();
 if(viewportDescriptor)Object.defineProperty(window,'visualViewport',viewportDescriptor);else Reflect.deleteProperty(window,'visualViewport');
 if(heightDescriptor)Object.defineProperty(window,'innerHeight',heightDescriptor);
});
function Shell(){const {shell:shellRef,header:headerRef,navigation:navigationRef}=useShellMetrics();return <div ref={shellRef} data-testid="shell"><header ref={headerRef} data-testid="header" data-height="56"/><nav ref={navigationRef} data-testid="navigation" data-height="72"/></div>}
function Panel({shown}:{shown:boolean}){const ref=useViewportPanel();return <section>{shown&&<div ref={ref} data-testid="panel" data-top="170"/>}</section>}

it('measures the header and the complete bottom navigation again when they resize',()=>{
 render(<Shell/>);const shell=screen.getByTestId('shell'),header=screen.getByTestId('header'),nav=screen.getByTestId('navigation');
 expect(shell.style.getPropertyValue('--shell-header-height')).toBe('56px');
 expect(shell.style.getPropertyValue('--shell-bottom-nav-height')).toBe('72px');
 expect(observers[0].targets).toEqual([header,nav]);
 header.dataset.height='80';nav.dataset.height='104';act(()=>observers[0].emit());
 expect(shell.style.getPropertyValue('--shell-header-height')).toBe('80px');
 expect(shell.style.getPropertyValue('--shell-bottom-nav-height')).toBe('104px');
 nav.dataset.height='0';act(()=>observers[0].emit());
 expect(shell.style.getPropertyValue('--shell-bottom-nav-height')).toBe('0px');
});

it('keeps keyboard geometry inside the visible viewport and ignores pinch magnification',()=>{
 render(<Shell/>);const shell=screen.getByTestId('shell');
 visible.height=430;visible.offsetTop=10;act(()=>visible.dispatchEvent(new Event('resize')));
 expect(shell.style.getPropertyValue('--shell-viewport-height')).toBe('430px');
 expect(shell.style.getPropertyValue('--shell-viewport-offset-top')).toBe('10px');
 expect(shell.style.getPropertyValue('--shell-viewport-bottom')).toBe('460px');
 visible.scale=2;act(()=>visible.dispatchEvent(new Event('resize')));
 expect(shell.style.getPropertyValue('--shell-viewport-height')).toBe('900px');
 expect(shell.style.getPropertyValue('--shell-viewport-bottom')).toBe('0px');
});

it('falls back to the layout viewport and removes observers and event listeners on unmount',()=>{
 Object.defineProperty(window,'visualViewport',{configurable:true,value:undefined});
 const view=render(<Shell/>),shell=screen.getByTestId('shell');
 Object.defineProperty(window,'innerHeight',{configurable:true,value:600});act(()=>window.dispatchEvent(new Event('resize')));
 expect(shell.style.getPropertyValue('--shell-viewport-height')).toBe('600px');
 const writes=vi.spyOn(shell.style,'setProperty');view.unmount();writes.mockClear();
 act(()=>window.dispatchEvent(new Event('resize')));
 expect(observers[0].disconnect).toHaveBeenCalledOnce();expect(writes).not.toHaveBeenCalled();
});

it('measures a chat panel after it mounts and when its heading or viewport changes',()=>{
 const view=render(<Panel shown={false}/>);expect(observers).toHaveLength(0);
 view.rerender(<Panel shown/>);const panel=screen.getByTestId('panel');
 expect(panel.style.getPropertyValue('--viewport-panel-top')).toBe('170px');
 expect(observers[0].targets).toEqual([panel,panel.parentElement]);
 panel.dataset.top='210';act(()=>observers[0].emit());
 expect(panel.style.getPropertyValue('--viewport-panel-top')).toBe('210px');
 visible.offsetTop=30;act(()=>visible.dispatchEvent(new Event('scroll')));
 expect(panel.style.getPropertyValue('--viewport-panel-top')).toBe('180px');
});
