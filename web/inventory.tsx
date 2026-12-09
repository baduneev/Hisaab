import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Boxes, PencilLine, Plus, Trash2 } from 'lucide-react';
import { ruleOf, type PriceRule, type Tier } from './pricing';
import { api, npr, num, send, type Product, type Stock, type Warehouse } from './api';
import { useApp, useData, DateText, refreshCompany } from './context';
import { Button, Empty, ErrorNotice, Field, Modal, PageHeading, QueryState, SearchInput, Select } from './components';
import { Money, Donut, StackBar } from './charts';

type StockLine = { product_id: string; name: string; unit: string; warehouse_id: string; quantity: string; average_cost?: string };
type Reason = 'opening' | 'supplier' | 'count';
/** Add or correct stock for one product: stock already on hand, a supplier delivery, or a count correction. */
function StockForm({ row, onClose }: { row: StockLine; onClose: () => void }) {
  const { t, me, warehouse: viewing } = useApp(); const cache = useQueryClient(); const navigate = useNavigate();
  const warehouses = useData<Warehouse[]>('/warehouses');
  const full = ['Owner', 'Accountant'].includes(me.role);
  const [reason, setReason] = useState<Reason>(full && Number(row.quantity) <= 0 ? 'opening' : 'supplier');
  const [direction, setDirection] = useState<'increase' | 'decrease'>('increase');
  const [warehouseId, setWarehouseId] = useState(me.warehouse_id || row.warehouse_id || viewing || (me.warehouses.length === 1 ? me.warehouses[0].id : ''));
  const wid = warehouseId;
  const needsCost = reason === 'opening' || (reason === 'count' && direction === 'increase');
  const save = useMutation({
    mutationFn: async ({ quantity, cost }: { quantity: string; cost: string }) => {
      const kind = reason === 'opening' ? 'opening_stock' : 'stock_adjustment';
      const doc = await send<{ id: string }>('/documents', { kind, date: me.today, warehouse_id: wid, ...(kind === 'stock_adjustment' ? { adjustment: direction } : {}), notes: reason === 'count' ? 'Stock count correction' : '', lines: [{ product_id: row.product_id, quantity, unit_price: needsCost ? cost : '0' }] });
      await send(`/documents/${doc.id}/post`, undefined, { 'Idempotency-Key': crypto.randomUUID() });
    },
    onSuccess: () => { refreshCompany(cache, me.tenant_id); onClose(); },
  });
  const options: [Reason, string, string][] = [
    ...(full ? [['opening', t('Stock I already have', 'पहिलेदेखि भएको मौज्दात'), t('What is on the shelf now. Use this when you start using Hisaab.', 'अहिले भएको मौज्दात। सुरुमा प्रयोग गर्नुहोस्।')]] as [Reason, string, string][] : []),
    ['supplier', t('Bought from a supplier', 'आपूर्तिकर्ताबाट किनेको'), t('Records a goods receipt, so the supplier bill can be matched later.', 'सामान प्राप्ति बनाउँछ, पछि बिलसँग मिलाउन।')],
    ['count', t('Correct after a stock count', 'गन्तीपछि सुधार'), t('Damaged, lost or found stock.', 'बिग्रेको, हराएको वा भेटिएको मौज्दात।')],
  ];
  return <Modal title={`${t('Add stock', 'मौज्दात थप्नुहोस्')}: ${row.name}`} onClose={onClose}>
    <fieldset className="choice-list"><legend>{t('Where is this stock from?', 'यो मौज्दात कहाँबाट?')}</legend>
      {options.map(([value, label, hint]) => <label key={value} className={`choice ${reason === value ? 'selected' : ''}`}><input type="radio" name="reason" value={value} checked={reason === value} onChange={() => setReason(value)}/><span><strong>{label}</strong><small>{hint}</small></span></label>)}
    </fieldset>
    {reason === 'supplier'
      ? <div className="form-actions"><button className="button quiet" type="button" onClick={onClose}>{t('Cancel', 'रद्द')}</button><button className="button" type="button" onClick={() => navigate(`/new/goods_receipt?product=${row.product_id}${wid ? `&warehouse=${wid}` : ''}`)}>{t('Open goods receipt', 'सामान प्राप्ति खोल्नुहोस्')}</button></div>
      : <form onSubmit={e => { e.preventDefault(); const d = new FormData(e.currentTarget); save.mutate({ quantity: String(d.get('quantity')), cost: String(d.get('cost') || '0') }); }}>
        {reason === 'count' && <div className="segmented" role="radiogroup" aria-label={t('Change', 'परिवर्तन')}>
          <label className={direction === 'increase' ? 'selected' : ''}><input type="radio" name="direction" checked={direction === 'increase'} onChange={() => setDirection('increase')}/>{t('Add (found or extra)', 'थप्ने')}</label>
          <label className={direction === 'decrease' ? 'selected' : ''}><input type="radio" name="direction" checked={direction === 'decrease'} onChange={() => setDirection('decrease')}/>{t('Remove (damaged or lost)', 'घटाउने')}</label>
        </div>}
        <div className="form-grid">
          <Select label={t('Warehouse', 'गोदाम')} value={wid} disabled={!!me.warehouse_id} onChange={e => setWarehouseId(e.target.value)} required><option value="">{t('Choose a warehouse', 'गोदाम छान्नुहोस्')}</option>{warehouses.data?.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>
          <Field label={`${t('Quantity', 'परिमाण')} (${row.unit})`} name="quantity" type="number" min="0.0001" step="any" required autoFocus inputMode="decimal"
            max={reason === 'count' && direction === 'decrease' && row.warehouse_id === wid ? row.quantity : undefined}/>
          {needsCost && <Field label={t('Cost per unit (NPR)', 'प्रति एकाइ लागत (रु.)')} name="cost" type="number" min="0.01" step="any" required inputMode="decimal" defaultValue={Number(row.average_cost) > 0 ? row.average_cost : ''} hint={t('What you paid for one unit. Used to value stock and work out profit.', 'एक एकाइको खरिद मूल्य। मौज्दात र नाफा हिसाबका लागि।')}/>}
        </div>
        <ErrorNotice error={save.error}/>
        <div className="form-actions"><button className="button quiet" type="button" onClick={onClose}>{t('Cancel', 'रद्द')}</button><Button type="submit" busy={save.isPending}>{reason === 'count' && direction === 'decrease' ? t('Remove stock', 'मौज्दात घटाउनुहोस्') : t('Add stock', 'मौज्दात थप्नुहोस्')}</Button></div>
      </form>}
  </Modal>;
}

type EditableProduct = Product & { track_stock?: boolean };
function ProductForm({onClose, product}:{onClose:()=>void; product?:EditableProduct}) {
  const {t,me}=useApp();const cache=useQueryClient();
  const editing=!!product;
  const [service,setService]=useState(product?.track_stock===false);
  const rule=ruleOf(product);
  const [method,setMethod]=useState<'fixed'|'area'|'tiers'>(rule?.method||'fixed');
  const [areaUnit,setAreaUnit]=useState<'sqft'|'sqm'>(rule?.area_unit||'sqft');
  const [tiers,setTiers]=useState<Tier[]>(rule?.tiers?.length?rule.tiers:[{min_quantity:'',unit_price:''}]);
  const [unit,setUnit]=useState(product?.unit||'');
  const units=me.company.units;
  const shownUnit=unit||(method==='area'?(areaUnit==='sqm'?'sq m':'sq ft'):service&&units.includes('job')?'job':me.company.default_unit);
  // Each list keeps the product's current value even if it was spelled outside the company's units.
  const unitChoices=(current?:string)=>current&&!units.includes(current)?[current,...units]:units;
  const all=useData<Product[]>('/products');
  const categories=[...new Set(['General',...(all.data||[]).map(p=>p.category||'General'),...(product?.category?[product.category]:[])])].sort((a,b)=>a.localeCompare(b));
  const [category,setCategory]=useState(product?.category||'General');const [newCategory,setNewCategory]=useState('');
  const chosenCategory=category==='__new'?newCategory.trim():category;
  // A new product's SKU follows the category until the user types their own.
  const [sku,setSku]=useState(product?.sku||'');const [ownSku,setOwnSku]=useState(editing);
  const suggested=useQuery({queryKey:[me.tenant_id,'/products/next-sku',chosenCategory],queryFn:()=>api<{sku:string}>(`/products/next-sku?category=${encodeURIComponent(chosenCategory||'General')}`),enabled:!ownSku});
  const shownSku=ownSku?sku:suggested.data?.sku??'';
  const pricing=():PriceRule=>method==='fixed'?null:method==='area'?{method,area_unit:areaUnit}:{method,tiers:tiers.filter(x=>x.min_quantity&&x.unit_price)};
  const mutation=useMutation({mutationFn:(value:unknown)=>editing?api(`/products/${product!.id}`,{method:'PUT',body:JSON.stringify(value)}):send('/products',value),onSuccess:()=>{refreshCompany(cache,me.tenant_id);onClose();}});
  return <Modal title={editing?t('Edit product','वस्तु सम्पादन'):t('Add product','वस्तु थप्नुहोस्')} onClose={onClose}><form onSubmit={e=>{e.preventDefault();const data=Object.fromEntries(new FormData(e.currentTarget)) as Record<string,unknown>;mutation.mutate({...data,category:chosenCategory,sku:shownSku,track_stock:!service,pricing:pricing(),...(service?{reorder_level:'0'}:{})});}}>
    <Field label={t('Product name','वस्तुको नाम')} name="name" required minLength={2} maxLength={180} autoFocus defaultValue={product?.name}/>
    <label className="check-row"><input type="checkbox" checked={service} onChange={e=>setService(e.target.checked)}/><span><strong>{t('Service or made-to-order','सेवा वा अर्डर अनुसार')}</strong> {t('No stock is kept and the price can change on every invoice, e.g. printing jobs, design, delivery.','मौज्दात राखिँदैन र हरेक बीजकमा मूल्य फरक हुन सक्छ।')}</span></label>
    <div className="form-grid">
      <Select label={t('Category','समूह')} value={category} onChange={e=>setCategory(e.target.value)}>{categories.map(c=><option key={c} value={c}>{c}</option>)}<option value="__new">{t('New category…','नयाँ समूह…')}</option></Select>
      {category==='__new'&&<Field label={t('New category name','नयाँ समूहको नाम')} value={newCategory} onChange={e=>setNewCategory(e.target.value)} required minLength={1} maxLength={80} autoFocus/>}
      <Field label="SKU" value={shownSku} maxLength={60} onChange={e=>{setOwnSku(true);setSku(e.target.value);}} placeholder={!ownSku&&suggested.isLoading?t('Working out the next code…','अर्को कोड निकाल्दै…'):undefined} hint={editing?t('A short unique code used to search.','खोज्न प्रयोग हुने छोटो कोड।'):t('Filled in from the category. Type over it to use your own code.','समूहबाट आफैं भरिन्छ। आफ्नै कोड चाहिए बदल्नुहोस्।')}/>
      <Select label={t('Base unit','आधार एकाइ')} name="unit" value={shownUnit} onChange={e=>setUnit(e.target.value)}>{unitChoices(shownUnit).map(u=><option key={u}>{u}</option>)}</Select>
      <Field label={method==='area'?t(`Rate per ${areaUnit==='sqm'?'sq m':'sq ft'} (NPR)`,`प्रति ${areaUnit==='sqm'?'वर्ग मि.':'वर्ग फु.'} दर (रु.)`):method==='tiers'?t('Price each, below the first quantity (NPR)','पहिलो परिमाणभन्दा कममा प्रति एकाइ मूल्य (रु.)'):service?t('Usual price (NPR)','सामान्य मूल्य (रु.)'):t('Sale price (NPR)','बिक्री मूल्य (रु.)')} name="sale_price" type="number" min="0" step="any" defaultValue={product?.sale_price??'0'} required hint={service&&method==='fixed'?t('Filled in on invoices; change it there for each job.','बीजकमा आफैं भरिन्छ; हरेक कामका लागि बदल्न सकिन्छ।'):undefined}/>
      {!service&&<><Select label={t('Pack unit','प्याक एकाइ')} name="pack_unit" defaultValue={product?.pack_unit||(units.includes('carton')?'carton':units.includes('pack')?'pack':me.company.default_unit)}>{unitChoices(product?.pack_unit).map(u=><option key={u}>{u}</option>)}</Select>
      <Field label={t('Base units per pack','एक प्याकमा आधार एकाइ')} name="pack_size" type="number" min="0.0001" step="any" defaultValue={product?.pack_size??'1'} required/>
      <Field label={t('Reorder level','न्यूनतम मौज्दात')} name="reorder_level" type="number" min="0" step="any" defaultValue={product?.reorder_level??'0'} required hint={t('You are alerted when stock falls to this level.','मौज्दात यति पुग्दा सूचना आउँछ।')}/></>}
    </div>
    <fieldset className="price-rule"><legend>{t('How is it priced on invoices?','बीजकमा मूल्य कसरी लाग्छ?')}</legend>
      <div className="segmented" role="group" aria-label={t('Pricing method','मूल्य तरिका')}>{([['fixed','One price','एउटै मूल्य'],['area','By size','नाप अनुसार'],['tiers','By quantity','परिमाण अनुसार']] as const).map(([value,en,ne])=><button key={value} type="button" aria-pressed={method===value} onClick={()=>{setMethod(value);if(value==='area'&&!unit)setUnit(areaUnit==='sqm'?'sq m':'sq ft');}}>{t(en,ne)}</button>)}</div>
      {method==='fixed'&&<p className="muted">{t('The sale price is filled in on each invoice line.','हरेक बीजक लाइनमा बिक्री मूल्य आफैं भरिन्छ।')}</p>}
      {method==='area'&&<><p className="muted">{t('For flex, banners, vinyl and boards. On the invoice you type width and height; the quantity is worked out and charged at the rate above.','फ्लेक्स, ब्यानर, भिनाइल र बोर्डका लागि। बीजकमा चौडाइ र उचाइ लेख्दा परिमाण आफैं निस्कन्छ।')}</p>
        <Select label={t('Charged per','दर')} value={areaUnit} onChange={e=>{const next=e.target.value as 'sqft'|'sqm';setAreaUnit(next);if(['sq ft','sq m',''].includes(unit))setUnit(next==='sqm'?'sq m':'sq ft');}}><option value="sqft">{t('Square foot (width and height in ft or inches)','वर्ग फुट (फुट वा इन्च)')}</option><option value="sqm">{t('Square metre (width and height in m or cm)','वर्ग मिटर (मिटर वा सेमी)')}</option></Select></>}
      {method==='tiers'&&<><p className="muted">{t('For cards, flyers and other runs that get cheaper in bulk. The invoice picks the price for the quantity entered.','कार्ड, पर्चा जस्ता थोकमा सस्तो हुने कामका लागि। बीजकले परिमाण अनुसार मूल्य छान्छ।')}</p>
        <div className="tier-rows">{tiers.map((tier,i)=><div className="tier-row" key={i}>
          <Field label={`${t('From quantity','परिमाणदेखि')} (${shownUnit}) ${i+1}`} type="number" min="0.0001" step="any" required value={tier.min_quantity} onChange={e=>setTiers(tiers.map((x,j)=>j===i?{...x,min_quantity:e.target.value}:x))}/>
          <Field label={`${t('Price each (NPR)','प्रति एकाइ (रु.)')} ${i+1}`} type="number" min="0" step="any" required value={tier.unit_price} onChange={e=>setTiers(tiers.map((x,j)=>j===i?{...x,unit_price:e.target.value}:x))}/>
          <button type="button" className="icon-button" aria-label={`${t('Remove quantity price','परिमाण मूल्य हटाउनुहोस्')} ${i+1}`} disabled={tiers.length===1} onClick={()=>setTiers(tiers.filter((_,j)=>j!==i))}><Trash2 size={16}/></button>
        </div>)}</div>
        <button type="button" className="button quiet" onClick={()=>setTiers([...tiers,{min_quantity:'',unit_price:''}])}><Plus size={15}/>{t('Add quantity price','परिमाण मूल्य थप्नुहोस्')}</button></>}
    </fieldset>
    <ErrorNotice error={mutation.error}/>
    <div className="form-actions"><button className="button quiet" type="button" onClick={onClose}>{t('Cancel','रद्द')}</button><Button type="submit" busy={mutation.isPending}>{editing?t('Save changes','परिवर्तन राख्नुहोस्'):t('Save product','वस्तु राख्नुहोस्')}</Button></div>
  </form></Modal>;
}

type StockRow = Pick<Stock,'product_id'|'name'|'unit'|'category'|'warehouse'|'warehouse_id'|'quantity'|'reorder_level'|'value'>;

/* Two pictures of the stock: which products are closest to running out, and where the money is tied up. */
function InventoryCharts({rows,finance}:{rows:StockRow[];finance:boolean}) {
  const {t,warehouse:viewing}=useApp();
  const products=Object.values(rows.reduce((m,x)=>{const p=m[x.product_id]||(m[x.product_id]={id:x.product_id,name:x.name,unit:x.unit,qty:0,reorder:Number(x.reorder_level),value:0,category:x.category});p.qty+=Number(x.quantity);p.value+=Number(x.value||0);return m;},{} as Record<string,{id:string;name:string;unit:string;qty:number;reorder:number;value:number;category:string}>));
  const watched=products.filter(p=>p.reorder>0).sort((a,b)=>a.qty/a.reorder-b.qty/b.reorder).slice(0,6);
  const sumBy=(key:'category'|'warehouse')=>Object.entries(rows.reduce((m,x)=>{if(x.warehouse_id||key==='category')m[x[key]]=(m[x[key]]||0)+Number(x.value||0);return m;},{} as Record<string,number>)).sort((a,b)=>b[1]-a[1]);
  const categories=sumBy('category').filter(([,v])=>v>0).slice(0,5);const total=categories.reduce((s,[,v])=>s+v,0);
  const places=sumBy('warehouse');
  if(!watched.length&&!(finance&&total))return null;
  return <div className={`chart-band ${finance&&total&&watched.length?'':'single'}`}>
    {watched.length>0&&<section className="card" aria-labelledby="cover-title"><div className="card-head"><div><h2 id="cover-title">{t('Stock against reorder level','न्यूनतम मौज्दातसँग तुलना')}</h2><p>{viewing?t('Closest to running out first, in this warehouse','सकिन लागेको पहिले, यो गोदामको'):t('Closest to running out first, all warehouses together','सकिन लागेको पहिले, सबै गोदाम जोडेर')}</p></div><Link className="text-link" to="/inventory?low=true">{t('Low stock','कम मौज्दात')}</Link></div>
      <ul className="cover-bars">{watched.map((p,i)=>{const scale=p.reorder*2;const low=p.qty<p.reorder;return <li key={p.id}><span className="name">{p.name}</span><span className="qty"><b>{num(p.qty)}</b> / {num(p.reorder)} {p.unit}</span><span className="cover-track" role="img" aria-label={`${p.name}: ${num(p.qty)} ${p.unit} on hand, reorder at ${num(p.reorder)}`}><span className={`fill grow-x ${low?'warn':''}`} style={{width:`${Math.min(p.qty/scale,1)*100}%`,animationDelay:`${250+i*90}ms`}}/><span className="mark" style={{left:'50%'}}/></span></li>;})}</ul>
      <div className="cover-key"><span><i className="dot" style={{background:'#e0a526'}}/>{t('Below reorder level','न्यूनतमभन्दा कम')}</span><span><i className="dot fine"/>{t('Enough stock','पर्याप्त')}</span><span><i className="mark-key"/>{t('Reorder level','न्यूनतम तह')}</span></div>
    </section>}
    {finance&&total>0&&<section className="card" aria-labelledby="value-title"><div className="card-head"><div><h2 id="value-title">{t('Where the stock value sits','मौज्दात मूल्य कहाँ छ')}</h2><p>{t('At moving average cost','चल औसत लागतमा')}</p></div></div>
      <Donut label={categories.map(([c,v])=>`${c} ${npr(v)}`).join(', ')} parts={categories.map(([,v],i)=>({value:v,className:`seg-${i}`}))}><span>{t('Stock value','मौज्दात मूल्य')}</span><Money value={total}/></Donut>
      <ul className="donut-legend">{categories.map(([c,v],i)=><li key={c}><i className={`dot seg-${i}`}/><span>{c}</span><strong>{npr(v)}</strong><small>{Math.round(v/total*100)}%</small></li>)}</ul>
      {places.length>1&&<><p className="split-label">{t('By warehouse','गोदाम अनुसार')}</p><StackBar label={t('Stock value by warehouse','गोदाम अनुसार मौज्दात मूल्य')} parts={places.map(([w,v],i)=>({key:w,label:w,value:v,cls:`p${i}`}))}/></>}
    </section>}
  </div>;
}

export default function Inventory() {
  const {t,me,warehouse:viewing}=useApp();const [params,setParams]=useSearchParams();const [adding,setAdding]=useState(false);const [editingId,setEditingId]=useState<string|null>(null);const [stocking,setStocking]=useState<StockLine|null>(null);const canEdit=['Owner','Accountant','Warehouse'].includes(me.role);const query=useData<Stock[]>('/stock');const products=useData<Product[]>('/products');const warehouses=useData<Warehouse[]>('/warehouses');
  const selectedProduct=params.get('product');const moves=useData<{id:string;document_id:string;warehouse_id:string;date:string;quantity:string;value?:string}[]>(`/stock/movements?product_id=${selectedProduct}`,!!selectedProduct);
  const finance=['Owner','Accountant','Viewer'].includes(me.role);const search=params.get('q')||'';const low=params.get('low')==='true';const warehouse=params.get('warehouse')||'';
  const update=(key:string,value:string)=>setParams(p=>{value?p.set(key,value):p.delete(key);return p;});
  const allRows=query.data?[...query.data,...(products.data||[]).filter(p=>!query.data?.some(s=>s.product_id===p.id)).map(p=>({id:p.id,product_id:p.id,name:p.name,sku:p.sku,category:p.category||'General',unit:p.unit||'piece',warehouse_id:'',warehouse:t('Not stocked yet','अहिलेसम्म मौज्दात छैन'),branch:'',quantity:'0',reorder_level:p.reorder_level,low_stock:Number(p.reorder_level)>0,sale_price:p.sale_price,...(finance?{value:'0',average_cost:'0'}:{})}))]:[];
  const filtered=allRows.filter(x=>(!warehouse||x.warehouse_id===warehouse)&&(!low||x.low_stock)&&(!selectedProduct||x.product_id===selectedProduct)&&`${x.name} ${x.sku} ${x.category}`.toLowerCase().includes(search.toLowerCase()));
  return <><PageHeading title={t('Inventory','मौज्दात')} description={t('The right stock, in the right place, at the right cost.','सही मौज्दात, सही ठाउँ र स्पष्ट लागत।')} action={['Owner','Accountant','Warehouse'].includes(me.role)&&<button className="button" onClick={()=>setAdding(true)}><Plus size={17}/>{t('Add product','वस्तु थप्नुहोस्')}</button>}/><div className="metric-row three"><Link className="metric" to="/inventory"><span>{t('Products','वस्तुहरू')}</span><strong>{products.data?.length??'—'}</strong><small>{t('Across your catalogue','सम्पूर्ण सूचीमा')}</small></Link><Link className="metric" to="/inventory?low=true"><span>{t('Below reorder level','न्यूनतम मौज्दातभन्दा कम')}</span><strong>{query.data?new Set(allRows.filter(x=>x.low_stock).map(x=>x.product_id)).size:'—'}</strong><small>{t('Review before purchasing','खरिदअघि समीक्षा गर्नुहोस्')}</small></Link><Link className="metric" to="/reports?tab=inventory"><span>{finance?t('Inventory value','मौज्दातको मूल्य'):t('Warehouses','गोदामहरू')}</span><strong>{query.data?finance?npr(query.data.reduce((sum,x)=>sum+Number(x.value||0),0)):warehouses.data?.length:'—'}</strong><small>{finance?t('Moving weighted-average cost','चल भारित औसत लागत'):t('Across your branches','शाखाहरूमा')}</small></Link></div>{query.data&&<InventoryCharts rows={allRows} finance={finance}/>}{me.role!=='Viewer'&&<div className="action-links">{['goods_receipt','transfer','stock_adjustment',...(['Owner','Accountant'].includes(me.role)?['opening_stock']:[])].map(k=><Link className="button quiet" key={k} to={`/new/${k}`}><Plus size={15}/>{k==='goods_receipt'?t('Receive stock','सामान प्राप्ति'):k==='transfer'?t('Transfer stock','स्थानान्तरण'):k==='opening_stock'?t('Opening stock','सुरु मौज्दात'):t('Adjust stock','समायोजन')}</Link>)}</div>}<section className="panel"><div className="table-toolbar"><SearchInput value={search} onChange={v=>update('q',v)} placeholder={t('Search products or SKU','वस्तु वा SKU खोज्नुहोस्')}/><div className="inline-filters">{!viewing&&<select aria-label="Warehouse filter" value={warehouse} onChange={e=>update('warehouse',e.target.value)}><option value="">{t('All warehouses','सबै गोदाम')}</option>{warehouses.data?.map(w=><option key={w.id} value={w.id}>{w.name}</option>)}</select>}<label className="checkbox-field"><input type="checkbox" checked={low} onChange={e=>update('low',e.target.checked?'true':'')}/>{t('Low stock only','कम मौज्दात मात्र')}</label>{selectedProduct&&<button className="text-button" onClick={()=>update('product','')}>{t('Clear product','वस्तु हटाउनुहोस्')}</button>}</div></div><QueryState query={query}>{()=>filtered.length?<div className="table-scroll" tabIndex={0}><table><thead><tr><th>{t('Product','वस्तु')}</th><th>{t('Warehouse','गोदाम')}</th><th className="numeric">{t('On hand','उपलब्ध')}</th><th className="numeric">{t('Reorder','न्यूनतम')}</th>{finance&&<><th className="numeric">{t('Avg. cost','औसत लागत')}</th><th className="numeric">{t('Stock value','मौज्दात मूल्य')}</th></>}<th>{t('Status','अवस्था')}</th>{canEdit&&<th className="row-actions-head"><span className="visually-hidden">{t('Actions','कार्य')}</span></th>}</tr></thead><tbody>{filtered.map(x=><tr key={x.id}><td><button className="record-link text-button" onClick={()=>update('product',x.product_id)}>{x.name}</button><small>{x.sku} / {x.category}{(products.data?.find(p=>p.id===x.product_id) as EditableProduct|undefined)?.track_stock===false?` / ${t('Service','सेवा')}`:''}</small></td><td>{x.warehouse}<small>{x.branch}</small></td><td className="numeric">{num(x.quantity)} <small>{x.unit}</small></td><td className="numeric">{num(x.reorder_level)}</td>{finance&&<><td className="numeric">{npr(x.average_cost)}</td><td className="numeric">{npr(x.value)}</td></>}<td>{(products.data?.find(p=>p.id===x.product_id) as EditableProduct|undefined)?.track_stock===false?<span className="status neutral">{t('Service','सेवा')}</span>:Number(x.quantity)<=0?<span className="status out-of-stock">{t('Out of stock','मौज्दात छैन')}</span>:<span className={`status ${x.low_stock?'low-stock':'current'}`}>{x.low_stock?t('Reorder','खरिद चाहिन्छ'):t('In stock','उपलब्ध')}</span>}</td>{canEdit&&<td className="row-actions"><div>{!(products.data?.find(p=>p.id===x.product_id) as EditableProduct|undefined)?.track_stock===false&&<button type="button" className="button quiet small" onClick={()=>setStocking(x)}><Plus size={14}/>{t('Add stock','मौज्दात थप्नुहोस्')}</button>}<button type="button" className="icon-button" onClick={()=>setEditingId(x.product_id)} aria-label={`${t('Edit','सम्पादन')} ${x.name}`} title={t('Edit product','वस्तु सम्पादन')}><PencilLine size={16}/></button></div></td>}</tr>)}</tbody></table></div>:<Empty title={allRows.length?t('No products match these filters','मिल्दो वस्तु छैन'):t('Your inventory starts here','मौज्दात यहाँबाट सुरु हुन्छ')} description={allRows.length?t('Clear your filters to see all products.','सबै वस्तु हेर्न फिल्टर हटाउनुहोस्।'):t('Add products, then receive goods or import opening stock.','वस्तु थपेर सामान प्राप्ति वा सुरु मौज्दात आयात गर्नुहोस्।')} action={<button className="button quiet" onClick={()=>setParams({})}>{t('Clear filters','फिल्टर हटाउनुहोस्')}</button>}/>}</QueryState></section>{selectedProduct&&<section className="panel"><div className="panel-heading"><h2>{t('Stock movement history','मौज्दातको इतिहास')}</h2></div><QueryState query={moves}>{rows=><div className="table-scroll"><table><thead><tr><th>Date</th><th>Warehouse</th><th className="numeric">Quantity change</th>{finance&&<th className="numeric">Value change</th>}<th>Document</th></tr></thead><tbody>{rows.map(x=><tr key={x.id}><td><DateText value={x.date}/></td><td>{warehouses.data?.find(w=>w.id===x.warehouse_id)?.name}</td><td className="numeric">{num(x.quantity)}</td>{finance&&<td className="numeric">{npr(x.value)}</td>}<td><Link to={`/documents/${x.document_id}`}>{t('View transaction','कारोबार हेर्नुहोस्')}</Link></td></tr>)}</tbody></table></div>}</QueryState></section>}{adding&&<ProductForm onClose={()=>setAdding(false)}/>}{stocking&&<StockForm row={stocking} onClose={()=>setStocking(null)}/>}{editingId&&products.data?.find(p=>p.id===editingId)&&<ProductForm product={products.data.find(p=>p.id===editingId)} onClose={()=>setEditingId(null)}/>}</>;
}
