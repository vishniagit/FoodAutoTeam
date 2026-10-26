import {MarketplaceWorkspace} from '../../../features/marketplaces/MarketplaceWorkspace';
import {Sales} from '../../../features/sales/Sales';
import {YandexMarket} from '../../../features/sales/YandexMarket';
export default function Page(){return <MarketplaceWorkspace kind="orders" providerDetails={<YandexMarket embedded/>}><Sales/></MarketplaceWorkspace>;}
