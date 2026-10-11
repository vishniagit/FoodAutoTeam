/** Decimal strings stay exact: no conversion of money to binary floating point. */
export function formatDashboardMoney(value:string|number):string {
 const input=String(value);
 const match=/^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(input);
 if(!match)return 'Нет данных';
 const integer=match[2].replace(/^0+(?=\d)/,'').replace(/\B(?=(\d{3})+(?!\d))/g,'\u00a0');
 return `${match[1]}${integer},${(match[3]||'').padEnd(2,'0')}\u00a0₽`;
}
