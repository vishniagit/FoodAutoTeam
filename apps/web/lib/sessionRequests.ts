/** Leases for shared workspace reads; an older session can never commit data. */
export type RequestLease={generation:number;revision:number};
export class SessionRequests<T> {
  private identity:T|null=null;
  private generation=0;
  private revision=0;
  activate(identity:T|null){this.identity=identity;this.generation++;this.revision++;}
  begin(identity:T):RequestLease|null {
    if(this.identity!==identity)return null;
    return {generation:this.generation,revision:++this.revision};
  }
  current(lease:RequestLease){return lease.generation===this.generation&&lease.revision===this.revision&&this.identity!==null;}
}
