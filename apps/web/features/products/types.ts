import type {components} from '../../lib/api.generated';
type Contract=components['schemas']['ProductView'];
export type Product=Pick<Contract,'id'|'code'|'name'|'category'|'brand'|'ean'|'status'|'version'|'units'|'returns'|'revenue'|'stock'|'stock_complete'|'days_stock'|'cost'|'price'|'margin'|'sales_complete'|'unit_factor_confirmed'|'updated_at'|'channels'|'photo_url'|'is_bundle'>&{offers?:{id:string;provider:string;external_sku:string;article:string;barcodes:string[];unit_factor:number|null;packaging:string|null;version:number}[];tasks?:{id:string;title:string}[]};
