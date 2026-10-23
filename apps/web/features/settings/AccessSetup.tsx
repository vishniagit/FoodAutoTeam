import Link from 'next/link';
import {Badge} from '../../ui';
import {HelpHeading} from '../../ui/ContextHelp';
export type AccessSetupData={public_role_login:boolean;oidc_configured:boolean;client_secret_configured:boolean;fields:{key:string;configured:boolean}[];steps:string[]};
export function AccessSetup({data}:{data:AccessSetupData}){return <section className="fat-panel" aria-labelledby="named-access-title" data-help-anchor>
 <HelpHeading as="h2" help={{id:'settings-access-setup.0c5505af'}} id="named-access-title">Именной вход сотрудников</HelpHeading>
 <div className="fat-row"><Badge tone={data.public_role_login?'warning':'success'}>{data.public_role_login?'Публичный выбор роли открыт':'Публичный выбор роли закрыт'}</Badge><Badge tone={data.oidc_configured?'success':'neutral'}>{data.oidc_configured?'Провайдер настроен':'Провайдер ещё не выбран'}</Badge></div>
 <p>Сейчас {data.public_role_login?'посетитель может войти через выбор роли.':'для входа используются личные аккаунты.'} Сотрудник в справочнике получает личный вход после связи с аккаунтом провайдера.</p>
 <ol>{data.steps.map(step=><li key={step}>{step}</li>)}</ol>
 <details><summary>Готовность серверных настроек</summary><ul>{data.fields.map(field=><li key={field.key}>{field.key}: {field.configured?'задано':'не задано'}</li>)}</ul><p>Секрет приложения: {data.client_secret_configured?'задан':'не задан (зависит от провайдера)'}. Значения реквизитов здесь не показываются.</p></details>
 <p><Link className="fat-link" href="/team/people">Сотрудники и роли</Link> · <Link className="fat-link" href="/settings/sessions">Активные сессии</Link></p>
 </section>}
