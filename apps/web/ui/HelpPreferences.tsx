'use client';
import {useId} from 'react';
import styles from './HelpPreferences.module.css';

export function HelpSettings(){
 const title=useId();
 return <section id="interface-settings" className="fat-panel" aria-labelledby={title}><h2 id={title}>Настройки интерфейса</h2><p className={styles.description}>Пояснения открываются по нажатию на ⓘ или клавишами Enter и пробел. На широком экране справка находится рядом с рабочей областью; на небольшом — открывается отдельным экраном. Нажмите «Назад» или Esc, чтобы вернуться к работе.</p></section>;
}
