import Link from 'next/link';
import type {KnowledgeDocument} from '../../lib/knowledge';
import {knowledgeBlocks} from '../../lib/knowledgeLinks';
import styles from './Knowledge.module.css';
import {HelpHeading} from '../../ui/ContextHelp';

const href=(document:KnowledgeDocument)=>'/team/knowledge?doc='+encodeURIComponent(document.code||document.id)+'#kb-doc';
export function KnowledgeHome({documents}:{documents:KnowledgeDocument[]}){
 const active=documents.filter(document=>!document.archived&&document.readable);
 const guides=knowledgeBlocks.flatMap(block=>{const document=active.find(document=>document.code===block.code);return document?[{...block,document}]:[]});
 const guideCodes=new Set(knowledgeBlocks.map(block=>block.code)),other=active.filter(document=>!guideCodes.has(document.code));
 return <>
  <section aria-labelledby="knowledge-blocks-title" data-help-anchor><HelpHeading as="h2" help={{id:'team-knowledge-home.2794f368'}} id="knowledge-blocks-title">Инструкции по блокам</HelpHeading><p className="fat-muted">Выберите блок, чтобы узнать, с чего начать и как выполнить работу.</p>
   {guides.length?<nav aria-label="Инструкции по блокам"><ul className={styles.guideGrid}>{guides.map(guide=><li key={guide.code}><Link className={styles.guideCard} href={href(guide.document)}><h3>{guide.label}</h3><p>{guide.description}</p><span>Открыть инструкцию →</span></Link></li>)}</ul></nav>:<p className="fat-muted">Инструкции по блокам пока не добавлены для вашей команды.</p>}
  </section>
  <section aria-labelledby="knowledge-other-title" data-help-anchor><HelpHeading as="h2" help={{id:'team-knowledge-home.df8bae30'}} id="knowledge-other-title">Документы команды</HelpHeading>{other.length?<ul className={styles.otherDocs}>{other.map(document=><li key={document.id}><Link className="fat-link" href={href(document)}>{document.title}</Link><span>{document.owner}</span></li>)}</ul>:<p className="fat-muted">Других документов пока нет.</p>}</section>
 </>;
}
