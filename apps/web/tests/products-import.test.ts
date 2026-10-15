import {describe,expect,it} from 'vitest';
import {guess,initial,problems} from '../features/products/Import';

const row=(x:Partial<Parameters<typeof initial>[0]>)=>({row:2,facts:{},candidates:[],links:[],defects:[],new_product_errors:[],...x});
describe('loading products from Excel',()=>{
 it('guesses columns from headers, each header once',()=>{
  expect(guess(['Артикул','Наименование товара','Категория','Торговая марка','Штрихкод','Цена розничная','Себестоимость','Остаток'])).toEqual(
   {code:'Артикул',name:'Наименование товара',category:'Категория',brand:'Торговая марка',ean:'Штрихкод',price:'Цена розничная',cost:'Себестоимость',stock:'Остаток'});
  expect(guess(['Код','Комментарий'])).toEqual({code:'Код'});
 });
 it('links a row to a product with the same barcode or article, creates a complete row, skips the rest',()=>{
  const c={sku_id:'s1',sku_version:3,code:'A1',name:'Пастила',ean:null};
  expect(initial(row({candidates:[{...c,reasons:['exact_ean']}]}))).toEqual({mode:'existing',sku_id:'s1',sku_version:3});
  expect(initial(row({candidates:[{...c,reasons:['normalized_name_hint_manual_only']}]}))).toEqual({mode:'create'});
  expect(initial(row({new_product_errors:[{field:'price',message:'Field required'}]}))).toEqual({mode:'skip'});
  expect(initial(row({defects:[{field:'ean',message:'Неверная контрольная цифра EAN-13'}],candidates:[{...c,reasons:['exact_internal_code']}]}))).toEqual({mode:'skip'});
 });
 it('explains why a row can not become a product',()=>{
  expect(problems(row({facts:{ean:'123',cost:'дорого',code:'a b'},defects:[{field:'code',message:'Повтор артикула внутри матрицы'}],new_product_errors:[{field:'price',message:'Input should be a valid decimal'},
   {field:'ean',message:'Value error, EAN-13 должен содержать 13 цифр'},{field:'cost',message:'Input should be a valid decimal'},{field:'code',message:"String should match pattern '^[\\w.-]+$'"}]})))
   .toEqual(['Повтор артикула внутри матрицы','Цена: не заполнено','Штрихкод: EAN-13 должен содержать 13 цифр','Себестоимость: нужно число','Артикул: только буквы, цифры, точка, дефис и подчёркивание']);
 });
});
