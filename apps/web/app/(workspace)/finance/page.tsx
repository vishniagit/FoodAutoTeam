import {MarketplaceWorkspace} from '../../../features/marketplaces/MarketplaceWorkspace';
import {Finance} from '../../../features/finance/Finance';
export default function Page(){return <MarketplaceWorkspace kind="finance" extraKinds={['payments']}><Finance/></MarketplaceWorkspace>;}
