'use client';
import Link from 'next/link';
import {MessageSquareText} from 'lucide-react';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {sessionScope} from '../../lib/sessionScope';
import {useSession} from './SessionBoundary';

export function ChatIndicator(){
 const user=useSession();
 const query=useQuery({queryKey:['chat-summary',sessionScope(user)],queryFn:()=>api<{available:boolean;unread_count:number}>('/v2/chats/summary'),refetchInterval:q=>q.state.data?.available===false?30000:5000,retry:false});
 const count=query.data?.unread_count??0;
 return <Link className="fat-button fat-button-ghost" href="/chats" aria-label={'Чаты'+(count?' · непрочитано '+count:'')} title="Рабочие чаты"><MessageSquareText size={19} aria-hidden="true"/>{count>0&&<span>{count>99?'99+':count}</span>}</Link>;
}
