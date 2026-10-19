/** Every word may match a different field; Russian ё/е are equivalent. */
export function textMatches(query:string,...values:(string|null|undefined)[]){
 const normalize=(value:string)=>value.toLocaleLowerCase('ru').replace(/ё/g,'е');
 const haystack=normalize(values.filter(Boolean).join(' '));
 return normalize(query).trim().split(/\s+/).filter(Boolean).every(word=>haystack.includes(word));
}
