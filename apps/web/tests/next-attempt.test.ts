import {it,expect} from 'vitest';
import {attemptLabel} from '../ui/NextAttempt';
it('uses current time instead of keeping an old countdown',()=>{const value='2026-10-22T03:41:00Z',at=Date.parse(value);expect(attemptLabel(value,at-120000)).toBe('через 2 мин');expect(attemptLabel(value,at)).toBe('время попытки наступило');expect(attemptLabel('bad',at)).toBe('Время попытки уточняется');});
