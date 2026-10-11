import {describe,expect,it} from 'vitest';
import {SessionRequests} from '../lib/sessionRequests';

describe('shared workspace session reads',()=>{
  it('cannot expose delayed finance data after a role switch',async()=>{
    const gate=new SessionRequests<object>();const finance={},viewer={};let shown:unknown=null;
    gate.activate(finance);const old=gate.begin(finance)!;
    let resolve!:(value:unknown)=>void;
    const delayed=new Promise(done=>{resolve=done;}).then(value=>{if(gate.current(old))shown=value;});
    gate.activate(viewer);const next=gate.begin(viewer)!;
    if(gate.current(next))shown={name:'Visible product'};
    resolve({cost:'Private finance field'});await delayed;
    expect(shown).toEqual({name:'Visible product'});
    expect(gate.begin(finance)).toBeNull();
  });
  it('logout invalidates a pending refresh',()=>{
    const gate=new SessionRequests<object>(),user={};gate.activate(user);
    const pending=gate.begin(user)!;gate.activate(null);
    expect(gate.current(pending)).toBe(false);expect(gate.begin(user)).toBeNull();
  });
  it('a newer refresh wins within the same session',()=>{
    const gate=new SessionRequests<object>(),user={};gate.activate(user);
    const older=gate.begin(user)!,newer=gate.begin(user)!;
    expect(gate.current(older)).toBe(false);expect(gate.current(newer)).toBe(true);
  });
  it('re-authenticating the same object invalidates its old lease',()=>{
    const gate=new SessionRequests<object>(),user={};gate.activate(user);
    const old=gate.begin(user)!;gate.activate(user);
    expect(gate.current(old)).toBe(false);expect(gate.current(gate.begin(user)!)).toBe(true);
  });
});
