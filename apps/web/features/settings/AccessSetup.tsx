import Link from 'next/link';
import {HelpHeading} from '../../ui/ContextHelp';
import styles from './Settings.module.css';
export type AccessSetupData={public_role_login:boolean;oidc_configured:boolean;client_secret_configured:boolean;fields:{key:string;configured:boolean}[];steps:string[]};
export function AccessSetup({data}:{data:AccessSetupData}){return <section className={'fat-panel '+styles.setup} aria-labelledby="named-access-title" data-help-anchor>
 <HelpHeading as="h2" help={{id:'settings-access-setup.0c5505af'}} id="named-access-title">Именной вход сотрудников</HelpHeading>
 <div className={styles.head}><span className={styles.state} data-tone={data.public_role_login?'warning':'success'}><i aria-hidden="true"/>{data.public_role_login?'Публичный выбор роли открыт':'Публичный выбор роли закрыт'}</span><span className={styles.state} data-tone={data.oidc_configured?'success':'neutral'}><i aria-hidden="true"/>{data.oidc_configured?'Провайдер настроен':'Провайдер ещё не выбран'}</span></div>
 <p className="fat-muted">Сейчас {data.public_role_login?'посетитель может войти через выбор роли.':'для входа используются личные аккаунты.'} Сотрудник в справочнике получает личный вход после связи с аккаунтом провайдера.</p>
 <details><summary>Как включить именной вход</summary><ol>{data.steps.map(step=><li key={step}>{step}</li>)}</ol></details>
 <details><summary>Готовность серверных настроек</summary><ul>{data.fields.map(field=><li key={field.key}>{field.key}: {field.configured?'задано':'не задано'}</li>)}</ul><p>Секрет приложения: {data.client_secret_configured?'задан':'не задан (зависит от провайдера)'}. Значения реквизитов здесь не показываются.</p></details>
 <p><Link className="fat-link" href="/team/people">Сотрудники и роли</Link> · <Link className="fat-link" href="/settings/sessions">Активные сессии</Link></p>
 </section>}
