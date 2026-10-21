/** Canonical page metadata. Register a page once in its workspace's pages module. */
export type NavItem={href:string;label:string;permission?:string;anyPermissions?:string[];redirectTo?:string};
export type PageGuide={title:string;purpose:string;steps:[string,string,string];root?:string};
export type KnowledgeLink={code:string;section:string};
export type Instruction={code:string;label:string;description:string};
export type PageDefinition=NavItem&{
 order:number;workspace:string;group:string;menuOrder?:number;objectHref?:string;tabOrder?:number;objectLabel?:string;objectOrder?:number;
 guide:Omit<PageGuide,'title'>;knowledge:KnowledgeLink;
};
export type WorkspaceSource={id:string;label:string;href:string;section?:boolean;maxGroups?:number;groups:{id:string;label:string}[];instruction:Instruction};
