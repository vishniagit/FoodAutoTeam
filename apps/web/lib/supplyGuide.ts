export const supplyGroups=[
 {id:'planning',label:'Планирование',paths:['/supply','/supply/ozon','/supply/turnover']},
 {id:'operations',label:'Заказы и поставки',paths:['/supply/orders','/supply/shipments']},
 {id:'stock',label:'Склад и остатки',paths:['/supply/warehouse','/supply/stock','/supply/wb','/supply/stuck','/supply/lots']},
 {id:'suppliers',label:'Поставщики и условия',paths:['/supply/suppliers','/supply/sourcing','/supply/rfq','/supply/contracts']},
] as const;
