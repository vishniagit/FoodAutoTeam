'use client';
import {useState} from 'react';
import {PageHeader} from '../../ui';
import {SearchInput} from '../../ui/SearchInput';
import {useSession} from './AppShell';
import {ToolDirectory} from './ToolDirectory';
export function ToolCatalog(){
 const user=useSession(),[query,setQuery]=useState('');
 return <div><PageHeader title="Служебные инструменты" subtitle="Поиск инструментов по названию и разделу"/><SearchInput type="search" label="Поиск служебных инструментов" placeholder="Название или раздел" value={query} onValueChange={setQuery}/><ToolDirectory user={user} query={query} full/></div>;
}
