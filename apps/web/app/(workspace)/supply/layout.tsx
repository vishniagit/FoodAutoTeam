import type {ReactNode} from 'react';
import styles from '../../../features/supply/SupplySection.module.css';
export default function SupplyLayout({children}:{children:ReactNode}){return <div className={styles.section}>{children}</div>;}
