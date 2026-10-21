export type MarketplaceSource={provider:string;name:string;enabled:boolean;updated_at:string|null;limitation:string|null};

export function SourceNotices({sources}:{sources?:MarketplaceSource[]}){
 return <>{sources?.filter(source=>source.limitation).map(source=><p className="fat-notice" key={source.provider}>{source.limitation}</p>)}</>;
}
