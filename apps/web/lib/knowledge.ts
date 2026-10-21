import {api} from './api';

export type KnowledgeSection={key:string;title:string;text:string};
export type KnowledgeDocument={
 id:string;code:string;version:number;revision:number;version_id:string;title:string;owner:string;source_ref:string;
 effective_from:string;review_on:string;review:'stale'|'soon'|'ok';archived:boolean;upcoming:boolean;access_roles:string[];readable:boolean;
 sections:KnowledgeSection[];updated_at:string;history:{id:string;revision:number;title:string;created_at:string;current:boolean}[];
};
export type KnowledgeData={items:KnowledgeDocument[];roles:Record<string,string>;today:string;can:{write:boolean}};
/** Shared by page help and the registry, with the same tenant-scoped query cache. */
export const loadKnowledge=()=>api<KnowledgeData>('/v2/team/knowledge');
