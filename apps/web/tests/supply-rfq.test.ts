import {describe,expect,it} from 'vitest';
import {deadline} from '../features/supply/Rfq';
describe('rfq deadline',()=>{it('end of the working day in Moscow with an explicit offset',()=>{expect(deadline('2026-10-21')).toBe('2026-10-21T18:00:00+03:00');expect(new Date(deadline('2026-10-21')).toISOString()).toBe('2026-10-21T15:00:00.000Z');});});
