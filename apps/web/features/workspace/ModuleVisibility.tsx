'use client';
import Link from 'next/link';
import {PageHeader} from '../../ui';
import {useSession} from './SessionBoundary';
export {ModuleVisibilityProvider,useModuleVisibility} from '../../ui/ModuleVisibilityContext';

export function HiddenModule(){
 const user=useSession();
 return <section className="fat-panel" data-ui="hidden-module"><PageHeader title="Модуль скрыт" subtitle="Этот модуль скрыт в настройках команды."/><div className="fat-row"><Link className="fat-button fat-button-secondary" href="/">На главную</Link>{user.permissions.includes('team.write')&&<Link className="fat-button" href="/settings/modules">Настроить модули</Link>}</div></section>;
}
