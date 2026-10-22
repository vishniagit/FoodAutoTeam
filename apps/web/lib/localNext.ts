/** Canonical local return paths only, including against control/segment tricks. */
export function localNext(value:string,origin:string){
 if(!value.startsWith('/')||value.includes('\\')||Array.from(value).some(character=>character.charCodeAt(0)<32||character.charCodeAt(0)===127))return '/';
 try{const url=new URL(value,origin);return url.origin===origin&&!url.pathname.startsWith('//')?url.pathname+url.search+url.hash:'/'}catch{return '/'}
}
