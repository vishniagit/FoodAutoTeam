'use client';
import {useLayoutEffect,useRef,useState} from 'react';
import {ArrowRight,ChevronRight,Search} from 'lucide-react';
import type {User} from '../lib/types';
import {sectionScenarios,stepDescriptions,type WorkScenario} from '../lib/workspaceScenarios';
import {groupForPage,navigationAllowed,primaryPages,type WorkspacePage} from './WorkspaceNavigation';
import './WorkspaceSectionDirectory.css';
import {HelpHeading} from '../ui/ContextHelp';
export function WorkspaceSectionDirectory({section,user,pages,onNavigate,initialScenario}:{initialScenario?:string|null;section:string;user:User;pages:readonly WorkspacePage[];onNavigate:(id:string,scenario?:string)=>void}){
 const latest=useRef(user);useLayoutEffect(()=>{latest.current=user;},[user]);
 const available=pages.filter(page=>navigationAllowed(user,page));
 const scenarios=(sectionScenarios[section]??[]).filter(scenario=>scenario.steps.some(id=>available.some(page=>page.id===id)));
 const [query,setQuery]=useState('');
 const normalize=(text:string)=>text.toLocaleLowerCase('ru').replaceAll('ё','е').trim();
 const tools=available.filter(page=>groupForPage(page.id)===section);
 const matches=tools.filter(page=>normalize(page.name+' '+(stepDescriptions[page.id]??'')).includes(normalize(query)));
 const featured=(primaryPages[section]??[]).flatMap(id=>tools.find(page=>page.id===id)??[]);
 const mainTools=featured.length?featured:tools.slice(0,4);
 const extraTools=tools.filter(page=>!mainTools.some(main=>main.id===page.id));
 const [selected,setSelected]=useState(initialScenario??scenarios[0]?.id??'');const scenario=scenarios.find(item=>item.id===selected)??scenarios[0];
 const selectedPages=(scenario?.steps??[]).flatMap(id=>{const page=available.find(item=>item.id===id);return page?[page]:[];});
 const known=new Set(scenarios.flatMap(item=>item.steps));const remaining=available.filter(page=>groupForPage(page.id)===section&&!known.has(page.id));
 function go(page:WorkspacePage,flow?:WorkScenario){if(latest.current===user&&navigationAllowed(user,page))onNavigate(page.id,flow?.id);}
 if(!tools.length&&!scenario)return <p role="status">В этом разделе нет доступных инструментов.</p>;
 function toolCard(page:WorkspacePage){return <button className="fat-button fat-button-secondary" type="button" key={page.id} onClick={()=>go(page)}><page.icon size={24} aria-hidden="true"/><span><strong>{page.name}</strong><small>{stepDescriptions[page.id]??'Открыть инструмент'}</small></span><ArrowRight size={18} aria-hidden="true"/></button>;}
 return <><section className="section-tool-directory" aria-label="Все инструменты раздела" data-help-anchor><header className="section-tool-header"><div><HelpHeading as="h2" help={{id:'workspace-section-directory.ad6b5670'}}>Инструменты раздела</HelpHeading><p>Откройте инструмент или выберите рабочий процесс ниже.</p></div><label className="section-tool-search"><Search size={20} aria-hidden="true"/><input type="search" aria-label="Найти инструмент в разделе" placeholder="Найти инструмент…" value={query} onChange={event=>setQuery(event.target.value)}/></label></header>{normalize(query)?<><div className="section-tool-grid">{matches.map(toolCard)}</div><p className="section-tool-count" role="status">{matches.length?'Найдено инструментов: '+matches.length:'Инструменты не найдены. Измените запрос.'}</p></>:<><div className="section-tool-grid">{mainTools.map(toolCard)}</div>{extraTools.length>0&&<details className="section-extra-tools"><summary>Все инструменты раздела · {tools.length}</summary><div className="section-tool-grid">{extraTools.map(toolCard)}</div></details>}</>}</section>{scenario&&<div className="section-directory"><aside className="scenario-list" aria-label="Рабочие процессы"><p className="section-kicker">Что нужно сделать</p>{scenarios.map(item=><button className="fat-control" type="button" key={item.id} aria-pressed={scenario.id===item.id} onClick={()=>setSelected(item.id)}><span>{item.title}</span><ChevronRight size={16} aria-hidden="true"/></button>)}</aside><section className="scenario-detail" aria-label={scenario.title}><header><p className="section-kicker">Рабочий процесс</p><h2>{scenario.title}</h2><p>{scenario.description}</p></header><ol className="scenario-steps">{selectedPages.map((page,index)=><li key={page.id}><span className="scenario-step-number" aria-hidden="true">{index+1}</span><button className="fat-button fat-button-secondary" type="button" aria-label={'Открыть: '+page.name} aria-describedby={'scenario-description-'+page.id} onClick={()=>go(page,scenario)}><span><strong>{page.name}</strong><small id={'scenario-description-'+page.id}>{stepDescriptions[page.id]??'Открыть инструмент и работать с доступными записями'}</small></span><ArrowRight size={17} aria-hidden="true"/></button></li>)}</ol><p className="scenario-footnote">Выберите нужный шаг. Переход открывает инструмент; действия и сохранение выполняются внутри него.</p>{remaining.length>0&&<details className="scenario-additional"><summary>Другие инструменты раздела · {remaining.length}</summary>{remaining.map(page=><button className="fat-button fat-button-secondary" key={page.id} type="button" onClick={()=>go(page)}>{page.name}<ArrowRight size={14} aria-hidden="true"/></button>)}</details>}</section></div>}</>;
}
