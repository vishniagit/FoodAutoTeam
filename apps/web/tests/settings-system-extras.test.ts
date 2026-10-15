import {describe,expect,it} from 'vitest';
import {area,speed} from '../features/settings/SystemExtras';

describe('system speed',()=>{
 it('names the area of a request path',()=>{
  expect(area('/v2/products/{sku_id}')).toBe('Товары');expect(area('/v2/tasks')).toBe('Задачи');expect(area('/auth/login')).toBe('Прочее');
 });
 it('counts slow answers, server failures and the slowest paths',()=>{
  const s=speed({since:'',no_data:false,recorded_requests:10,latency_mean_ms:300,
   latency_buckets:[{upper_bound_ms:500,count:6},{upper_bound_ms:1000,count:1},{upper_bound_ms:2500,count:2},{upper_bound_ms:null,count:1}],
   series:[{method:'GET',route_template:'/v2/products',status_class:'2xx',count:3,latency_mean_ms:100},{method:'GET',route_template:'/v2/products',status_class:'5xx',count:1,latency_mean_ms:900},
    {method:'GET',route_template:'/v2/sales',status_class:'2xx',count:5,latency_mean_ms:400},{method:'POST',route_template:'/v2/tasks',status_class:'4xx',count:1,latency_mean_ms:5000}]});
  expect(s.slow).toBe(3);expect(s.server).toBe(1);
  expect(s.slowest).toEqual([{path:'GET /v2/sales',count:5,mean:400},{path:'GET /v2/products',count:4,mean:300}]);
 });
});
