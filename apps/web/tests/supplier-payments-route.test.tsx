import {expect,it,vi} from 'vitest';
import Page from '../app/(workspace)/finance/cashflow/page';
import {permanentRedirect} from 'next/navigation';
vi.mock('next/navigation',()=>({permanentRedirect:vi.fn(()=>{throw Error('redirect')})}));
it('redirects old supplier payment links and preserves order and period context',async()=>{
 await expect(Page({searchParams:Promise.resolve({order:'synthetic order',period:'30',filter:['open','late']})})).rejects.toThrow('redirect');
 expect(permanentRedirect).toHaveBeenCalledWith('/finance/supplier-payments?order=synthetic+order&period=30&filter=open&filter=late');
});
