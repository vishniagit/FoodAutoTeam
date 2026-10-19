import {redirect} from 'next/navigation';

/** Historical bookmark: the maintained report lives in the sales workspace. */
export default function MarketplaceReportsPage() {
  redirect('/sales/report');
}
