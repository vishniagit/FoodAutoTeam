import type {User} from './types';

/** Access policy is a set: reordering roles or permissions does not create another session. */
export function sessionScope(user:User){
 return JSON.stringify([user.tenant_id??null,user.id??null,[...new Set(user.roles)].sort(),[...new Set(user.permissions)].sort()]);
}
