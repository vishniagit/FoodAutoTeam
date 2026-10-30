export type MarketplaceSource={provider:string;name:string;enabled:boolean;updated_at:string|null;limitation:string|null};

/** Marketplaces that sent nothing, as one quiet line under the header. */
export function SourceNotices({sources}:{sources?:MarketplaceSource[]}){const list=sources?.filter(source=>source.limitation)??[];
 return list.length?<p className="fat-muted">{list.map((source,i)=><span key={source.provider}>{i>0&&' · '}{source.limitation}</span>)}</p>:null;
}
