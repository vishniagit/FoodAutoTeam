'use client';
import Link from 'next/link';
import {useQuery} from '@tanstack/react-query';
import {loadKnowledge} from '../lib/knowledge';
import {instructionHref} from '../lib/knowledgeLinks';

/** Mounted only when help is expanded; shares the knowledge registry cache. */
export function InstructionLink({path}:{path:string}){
 const query=useQuery({queryKey:['knowledge'],queryFn:loadKnowledge,staleTime:60000});
 const href=instructionHref(path,query.data?.items??[]);
 return href?<Link className="fat-link" href={href}>Подробнее в инструкции блока</Link>:null;
}
