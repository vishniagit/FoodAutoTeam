export type ScopedLease={generation:number;lane:string;revision:number};
/** Independent read lanes: parallel catalog/employee responses don't cancel each other. */
export class ScopedWorkspaceRequests<T>{
 private identity:T|null=null;private generation=0;private lanes=new Map<string,number>();
 activate(identity:T|null){this.identity=identity;this.generation++;this.lanes.clear();}
 begin(identity:T,lane:string):ScopedLease|null{if(this.identity!==identity)return null;const revision=(this.lanes.get(lane)||0)+1;this.lanes.set(lane,revision);return {generation:this.generation,lane,revision};}
 current(lease:ScopedLease){return this.identity!==null&&lease.generation===this.generation&&this.lanes.get(lease.lane)===lease.revision;}
}
