export const supplyGroups=[
 {id:'planning',label:'Планирование',paths:['/supply','/supply/ozon','/supply/turnover']},
 {id:'operations',label:'Заказы и отгрузки',paths:['/supply/orders','/supply/shipments']},
 {id:'stock',label:'Остатки',paths:['/supply/stock','/supply/warehouse','/supply/wb','/supply/stuck','/supply/lots']},
 {id:'suppliers',label:'Поставщики',paths:['/supply/suppliers','/supply/sourcing','/supply/rfq','/supply/contracts']},
] as const;
