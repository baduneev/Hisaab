import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowDownLeft, ArrowUpRight, Boxes, CheckCheck, ChevronRight, Landmark, Plus, Truck, TriangleAlert, Wallet } from 'lucide-react';
import { DateText, useApp, useData, useDayLabels } from './context';
import { npr, num, type Summary } from './api';
import { Empty, PageHeading, QueryState } from './components';
import { BackupButton } from './backup';
import { AreaTrend, Money,  Donut, Gauge } from './charts';

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const initials = (name: string) => name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase();


/* Money in vs money out for each day of the period, as paired pill bars. */
function CashFlowChart({ history, today, start, end }: { history: Summary['history']; today: string; start: string; end: string }) {
  const { t } = useApp();
  const label = useDayLabels(start, end < today ? end : today);
  const byDate = new Map(history.map(d => [d.date, d]));
  const last = end < today ? end : today;
  const days: { date: string; sold: number; cashIn: number; cashOut: number }[] = [];
  for (const d = new Date(start + 'T12:00:00'); days.length < 62; d.setDate(d.getDate() + 1)) {
    const date = isoDay(d); if (date > last) break;
    const h = byDate.get(date); days.push({ date, sold: Number(h?.sales ?? 0), cashIn: Number(h?.cash_in ?? 0), cashOut: Number(h?.cash_out ?? 0) });
  }
  if (!days.some(d => d.sold || d.cashIn || d.cashOut)) return <Empty title={t('Nothing posted yet this period', 'यस अवधिमा केही प्रविष्ट भएको छैन')} description={t('Sales, receipts and payments appear here as they are posted.', 'बिक्री, प्राप्ति र भुक्तानी यहाँ देखिन्छ।')}/>;
  const top = Math.max(...days.flatMap(d => [d.sold, d.cashIn, d.cashOut]), 1);
  const step = 10 ** Math.floor(Math.log10(top));
  const max = Math.ceil(top / step) * step;
  const left = 56, right = 708, base = 214, height = 190;
  const slot = (right - left) / days.length;
  const bar = Math.max(Math.min(slot * 0.22, 14), 3);
  const y = (v: number) => base - (v / max) * height;
  const every = Math.max(1, Math.ceil(days.length / 10));
  const pill = (x: number, v: number, cls: string, i: number) => { const h = Math.max(base - y(v), v ? bar : 0); if (!h) return null; const r = Math.min(bar / 2, h); return <path d={`M${x},${base} V${base - h + r} A${r},${r} 0 0 1 ${x + bar},${base - h + r} V${base} Z`} className={`grow ${cls}`} style={{ animationDelay: `${400 + i * 45}ms` }}/>; };
  return <svg className="sales-chart cash-chart" viewBox="0 0 720 250" role="img" aria-label={t('Sales, money collected and money paid out each day this period, in rupees.', 'यस अवधिमा दैनिक बिक्री, उठेको र तिरेको रकम, रुपैयाँमा।')}>
    {[0, 0.25, 0.5, 0.75, 1].map(f => <g key={f}><line x1={left} x2={right} y1={y(max * f)} y2={y(max * f)} className={f ? 'chart-grid' : 'chart-base'}/><text x={left - 10} y={y(max * f) + 4} textAnchor="end" className="chart-label">{max * f >= 1000 ? `${num(Math.round(max * f / 100) / 10)}k` : num(max * f)}</text></g>)}
    {days.map((d, i) => { const cx = left + slot * i + slot / 2; return <g key={d.date}>
      <title>{`${d.date}: ${npr(d.sold)} sold, ${npr(d.cashIn)} collected, ${npr(d.cashOut)} paid out`}</title>
      {pill(cx - bar * 1.5 - 3, d.sold, d.date === today ? 'bar-sold today' : 'bar-sold', i)}
      {pill(cx - bar / 2, d.cashIn, 'bar-in', i)}
      {pill(cx + bar / 2 + 3, d.cashOut, 'bar-out', i)}
      {i % every === 0 && <text x={cx} y="242" textAnchor="middle" className={d.date === today ? 'chart-label strong' : 'chart-label'}>{label(d.date)}</text>}
    </g>; })}
  </svg>;
}

function greeting(t: (en: string, ne: string) => string) {
  const hour = Number(new Date().toLocaleString('en-GB', { hour: '2-digit', hour12: false, timeZone: 'Asia/Kathmandu' }));
  return hour < 12 ? t('Good morning', 'शुभ प्रभात') : hour < 17 ? t('Good afternoon', 'शुभ दिन') : t('Good evening', 'शुभ सन्ध्या');
}

export function Overview() {
  const { t, me } = useApp();
  const [period, setPeriod] = useState<'current' | 'previous'>('current');
  const date = new Date(me.today + 'T12:00:00');
  const priorEnd = new Date(date.getFullYear(), date.getMonth(), 0);
  const query = useData<Summary>(period === 'current' ? '/reports/summary' : `/reports/summary?start=${isoDay(new Date(priorEnd.getFullYear(), priorEnd.getMonth(), 1))}&end=${isoDay(priorEnd)}`);
  const trendStart = new Date(date); trendStart.setDate(trendStart.getDate() - 89);
  const trend = useData<Summary>(`/reports/summary?start=${isoDay(trendStart)}&end=${me.today}`);
  const trendLabel = useDayLabels(isoDay(trendStart), me.today);
  const canInvoice = ['Owner', 'Accountant', 'Sales'].includes(me.role);
  const canRecord = me.role !== 'Viewer';
  const when = period === 'current' ? t('this month', 'यो महिना') : t('last month', 'गत महिना');
  return <><PageHeading title={`${greeting(t)}, ${me.name.split(' ')[0]}`} description={t(`Here is where ${me.company.name} stands today.`, `${me.company.name} को आजको अवस्था यहाँ छ।`)} action={<div className="heading-actions"><div className="segmented" role="group" aria-label={t('Report period', 'प्रतिवेदन अवधि')}>{(['current', 'previous'] as const).map(p => <button key={p} type="button" aria-pressed={period === p} onClick={() => setPeriod(p)}>{p === 'current' ? t('This month', 'यो महिना') : t('Last month', 'गत महिना')}</button>)}</div><BackupButton/>{canInvoice && <Link className="button" to="/new/sale"><Plus size={17}/>{t('New invoice', 'नयाँ बीजक')}</Link>}</div>}/>
    <QueryState query={query}>{data => {
      const sales = Number(data.sales), net = Number(data.net_profit);
      const receivable = Math.max(Number(data.receivables), 0);
      const overdue = Math.min(Number(data.overdue), receivable);
      const overdueShare = receivable ? overdue / receivable : 0;
            const queue = [...data.collections].sort((a, b) => b.days_overdue - a.days_overdue).slice(0, 6);
      const dues = [...data.supplier_dues].sort((a, b) => a.due_date.localeCompare(b.due_date)).slice(0, 4);
      const lateDues = data.supplier_dues.filter(x => x.days_overdue > 0).length;
      const periodIn = data.history.reduce((s, d) => s + Number(d.cash_in), 0), periodOut = data.history.reduce((s, d) => s + Number(d.cash_out), 0);
      const balanced = data.checks.journal_balanced && data.checks.inventory_reconciled;
      const spend = [
        { label: t('Goods cost', 'सामानको लागत'), value: Number(data.cost_of_goods_sold) },
        { label: t('Expenses', 'खर्च'), value: Number(data.expenses) },
        { label: t('Net profit', 'खुद नाफा'), value: net, keep: true },
      ];
      return <div className="dash">
        <section className="card balance-card" aria-labelledby="balance-title">
          <div className="balance-main">
            <h2 id="balance-title" className="card-kicker">{t('Cash and bank, all accounts', 'नगद र बैंक, सबै खाता')}</h2>
            <Money value={data.cash} className="hero-figure"/>
            <p className="balance-sub"><span className={net < 0 ? 'chip chip-risk' : 'chip chip-good'}>{net < 0 ? <ArrowDownLeft size={14}/> : <ArrowUpRight size={14}/>}{npr(net)}</span>{t('net profit', 'खुद नाफा')} {when}</p>
            {canRecord && <div className="balance-actions"><Link className="button quiet" to="/new/receipt"><ArrowDownLeft size={16}/>{t('Record receipt', 'प्राप्ति लेख्नुहोस्')}</Link><Link className="button quiet" to="/new/payment"><ArrowUpRight size={16}/>{t('Record payment', 'भुक्तानी लेख्नुहोस्')}</Link></div>}
          </div>
          <div className="balance-accounts"><h3>{t('Where it sits', 'रकम कहाँ छ')}</h3><ul>
            {[{ icon: <Wallet size={18}/>, label: t('Cash in hand', 'हातमा नगद'), value: Number(data.cash_in_hand) }, { icon: <Landmark size={18}/>, label: t('QR, bank & cheque', 'QR, बैंक र चेक'), hint: t('From payments recorded in Hisaab', 'हिसाबमा लेखिएका भुक्तानीबाट'), value: Number(data.bank) }, { icon: <Boxes size={18}/>, label: t('Stock at cost', 'लागतमा मौज्दात'), value: Number(data.inventory_value) }].map((row, i, all) => { const max = Math.max(...all.map(r => r.value), 1); return <li key={row.label}><span className="acct-icon">{row.icon}</span><div className="acct-body"><div className="acct-row"><span className="acct-name">{row.label}</span><strong>{npr(row.value)}</strong></div>{'hint' in row && row.hint && <small className="acct-hint">{row.hint}</small>}<span className="track thin"><span className="fill grow-x" style={{ width: `${Math.max(row.value / max, 0) * 100}%`, animationDelay: `${500 + i * 150}ms` }}/></span></div></li>; })}
          </ul></div>
          <div className="balance-trend">{trend.data && (() => {
            const hist = new Map(trend.data.history.map(h => [h.date, Number(h.cash_in) - Number(h.cash_out)]));
            const dates: string[] = []; for (const d = new Date(trendStart); isoDay(d) <= me.today; d.setDate(d.getDate() + 1)) dates.push(isoDay(d));
            let running = Number(trend.data.cash); const values: number[] = [];
            for (let i = dates.length - 1; i >= 0; i--) { values[i] = running; running -= hist.get(dates[i]) ?? 0; }
            const points = dates.map((d, i) => ({ date: d, value: values[i] })).filter((_, i) => (dates.length - 1 - i) % 7 === 0);
            return <><p className="trend-caption">{t('Cash and bank over the last 90 days', 'पछिल्लो ९० दिनको नगद र बैंक')}</p><AreaTrend format={trendLabel} points={points} label={t('Cash and bank balance for each of the last 90 days', 'पछिल्लो ९० दिनको दैनिक नगद र बैंक मौज्दात')} endLabel={`${t('Today', 'आज')} ${npr(Number(trend.data.cash))}`}/></>;
          })()}</div>
        </section>

        <section className="card collect-card" aria-labelledby="collect-health">
          <div className="card-head"><h2 id="collect-health">{t('To collect', 'उठाउन बाँकी')}</h2><span className={overdueShare > 0.25 ? 'chip chip-risk' : 'chip chip-good'}>{overdueShare > 0.25 ? t('Follow up', 'फलोअप गर्नुहोस्') : t('Healthy', 'राम्रो')}</span></div>
          <Gauge value={overdueShare} tone={overdueShare > 0.25 ? 'risk' : 'good'} label={t(`${Math.round(overdueShare * 100)}% of the balance to collect is overdue`, `उठाउन बाँकीको ${Math.round(overdueShare * 100)}% भाका नाघेको`)}><strong>{Math.round(overdueShare * 100)}%</strong><span>{t('overdue', 'भाका नाघेको')}</span></Gauge>
          <Money value={data.receivables} className="mid-figure center"/>
          <dl className="split-figures"><div><dt><i className="dot late"/>{t('Overdue', 'भाका नाघेको')}</dt><dd className={overdue > 0 ? 'at-risk' : ''}>{npr(overdue)}</dd></div><div><dt><i className="dot fine"/>{t('Not yet due', 'भाका बाँकी')}</dt><dd>{npr(Math.max(receivable - overdue, 0))}</dd></div></dl>
          {(() => { const late = data.collections.filter(c => c.days_overdue > 0); if (!late.length) return null; const n = late.length, people = new Set(late.map(c => c.contact_id)).size, oldest = Math.max(...late.map(c => c.days_overdue)); return <p className="collect-count">{t(`${n} ${n === 1 ? 'invoice' : 'invoices'} overdue from ${people} ${people === 1 ? 'customer' : 'customers'}. The oldest is ${oldest} days late.`, `${people} ग्राहकका ${n} बीजकको भाका नाघेको छ। सबैभन्दा पुरानो ${oldest} दिन ढिला छ।`)}</p>; })()}
          <Link className="text-link collect-link" to="/reports?tab=receivables">{t('Receivables aging', 'उठाउन बाँकीको उमेर')}<ChevronRight size={15}/></Link>
        </section>

        <section className="card chart-card" aria-labelledby="flow-title">
          <div className="card-head"><div><h2 id="flow-title">{t('Cash flow', 'नगद प्रवाह')}</h2><p>{t('What you sold, collected and paid out, day by day', 'दैनिक बिक्री, उठेको र तिरेको रकम')}</p></div><div className="chart-legend"><span><i className="legend-sold"/>{t('Sold', 'बिक्री')}</span><span><i className="legend-in"/>{t('Collected', 'उठेको')}</span><span><i className="legend-out"/>{t('Paid out', 'तिरेको')}</span></div></div>
          <div className="flow-totals"><div><span>{t('Sold', 'बिक्री')}</span><strong>{npr(sales)}</strong></div><div><span>{t('Collected', 'उठेको')}</span><strong>{npr(periodIn)}</strong></div><div><span>{t('Paid out', 'तिरेको')}</span><strong>{npr(periodOut)}</strong></div><div className="flow-net"><span>{t('Net cash', 'खुद नगद')} {when}</span><strong>{periodIn - periodOut >= 0 ? '+' : ''}{npr(periodIn - periodOut)}</strong></div></div>
          <CashFlowChart history={data.history} today={me.today} start={data.period.start} end={data.period.end}/>
        </section>

        <section className="card spend-card" aria-labelledby="spend-title">
          <div className="card-head"><div><h2 id="spend-title">{t('Where the sales went', 'बिक्री कहाँ गयो')}</h2><p>{t('Each rupee sold', 'बिक्रीको प्रत्येक रुपैयाँ')} {when}</p></div></div>
          {!sales ? <Empty title={t('No sales yet', 'बिक्री छैन')} description={t('Post an invoice to see how each rupee splits.', 'बीजक प्रविष्ट गरेपछि यहाँ देखिन्छ।')}/> : <><Donut parts={spend.map((row, i) => ({ value: row.value, className: `seg-${i}` }))} label={t('Split of sales into cost of goods, expenses and net profit', 'बिक्रीको लागत, खर्च र नाफामा बाँडफाँट')}><span>{t('Sold', 'बिक्री')}</span><Money value={sales}/></Donut>
          <ul className="donut-legend">{spend.map((row, i) => <li key={row.label}><i className={`dot seg-${i}`}/><span>{row.label}</span><strong className={row.value < 0 ? 'at-risk' : ''}>{npr(row.value)}</strong><small>{Math.round((row.value / sales) * 100)}%</small></li>)}</ul></>}
          <Link className="text-link" to="/reports?tab=profit">{t('Profit and loss', 'नाफा नोक्सान')}<ChevronRight size={15}/></Link>
        </section>

        <section className="card list-card collection-panel" aria-labelledby="collect-title">
          <div className="card-head"><div><h2 id="collect-title">{t('Collect first', 'पहिले उठाउनुहोस्')}</h2><p>{t('Oldest unpaid invoices first', 'सबैभन्दा पुराना बाँकी बीजक पहिले')}</p></div><Link className="text-link" to="/reports?tab=receivables">{t('View all', 'सबै हेर्नुहोस्')}<ChevronRight size={15}/></Link></div>
          {(() => { const buckets = [{ label: t('Not due', 'भाका बाँकी'), test: (d: number) => d <= 0, cls: 'b0' }, { label: t('1–30 days', '१–३० दिन'), test: (d: number) => d > 0 && d <= 30, cls: 'b1' }, { label: t('31–60 days', '३१–६० दिन'), test: (d: number) => d > 30 && d <= 60, cls: 'b2' }, { label: t('61–90 days', '६१–९० दिन'), test: (d: number) => d > 60 && d <= 90, cls: 'b3' }, { label: t('Over 90', '९० भन्दा बढी'), test: (d: number) => d > 90, cls: 'b4' }].map(b => ({ ...b, value: data.collections.filter(c => b.test(c.days_overdue)).reduce((s2, c) => s2 + Number(c.amount), 0) })); const total = buckets.reduce((s2, b) => s2 + b.value, 0); return total > 0 && <div className="aging"><div className="aging-bar" role="img" aria-label={buckets.map(b => `${b.label} ${npr(b.value)}`).join(', ')}>{buckets.filter(b => b.value > 0).map((b, i) => <span key={b.cls} className={`grow-x ${b.cls}`} style={{ width: `${(b.value / total) * 100}%`, animationDelay: `${400 + i * 120}ms` }}/>)}</div><ul className="aging-legend">{buckets.map(b => <li key={b.cls}><i className={`dot ${b.cls}`}/>{b.label}<strong>{npr(b.value)}</strong></li>)}</ul></div>; })()}
          {!queue.length ? <Empty title={t('Every invoice is paid', 'सबै बीजकको भुक्तानी भयो')} description={t('New credit sales show up here when they fall due.', 'उधारो बिक्रीको भाका आएपछि यहाँ देखिन्छ।')}/> : <table className="row-list"><caption className="sr-only">{t('Invoices to collect', 'उठाउनुपर्ने बीजक')}</caption><tbody>{queue.map(row => <tr key={row.id}><td className="row-avatar"><span aria-hidden="true">{initials(row.contact_name)}</span></td><td className="row-main"><Link to={`/contacts/${row.contact_id}`}>{row.contact_name}</Link><Link className="row-sub" to={row.href}>{row.number}</Link></td><td className="numeric row-amount">{npr(row.amount)}</td><td className="row-status">{row.days_overdue ? <span className="status overdue">{row.days_overdue} {t('days late', 'दिन ढिला')}</span> : <span className="status current">{t('Not due', 'भाका बाँकी')}</span>}</td></tr>)}</tbody></table>}
        </section>

        <section className="card bills-card" aria-labelledby="bills-title">
          <div className="card-head"><h2 id="bills-title">{t('Supplier payments', 'आपूर्तिकर्ता भुक्तानी')}</h2>{lateDues > 0 && <span className="chip chip-dark">{lateDues} {t('late', 'ढिला')}</span>}</div>
          {!dues.length ? <p className="card-empty">{t('Nothing owed to suppliers right now.', 'अहिले आपूर्तिकर्तालाई तिर्न बाँकी छैन।')}</p> : <ul className="bill-list">{dues.map((d, i) => <li key={d.id} className={i === 0 ? 'next' : ''}><Link to={d.href}><span className="bill-icon"><Truck size={17}/></span><span className="bill-main"><strong>{d.contact_name}</strong><small>{d.days_overdue ? <span className="at-risk">{d.days_overdue} {t('days late', 'दिन ढिला')}</span> : <>{t('Due', 'भाका')} <DateText value={d.due_date}/></>}</small></span><strong className="numeric">{npr(d.amount)}</strong></Link></li>)}</ul>}
          <p className="bills-foot">{t('Due within 7 days', '७ दिनभित्र तिर्नुपर्ने')}<strong>{npr(data.upcoming_dues)}</strong></p>
        </section>

        <section className="card reorder-card" aria-labelledby="reorder-title">
          <div className="card-head"><h2 id="reorder-title">{t('Reorder soon', 'छिट्टै अर्डर गर्नुहोस्')}</h2><Link className="text-link" to="/inventory?low=true">{t('Stock', 'मौज्दात')}<ChevronRight size={15}/></Link></div>
          {!data.stock_alerts.length ? <p className="card-empty">{t('Every product is above its reorder level.', 'सबै वस्तु न्यूनतम मौज्दातभन्दा माथि छन्।')}</p> : <ul className="reorder-list">{data.stock_alerts.slice(0, 4).map(x => { const pct = Math.min(Number(x.quantity) / Math.max(Number(x.reorder_level), 1), 1); return <li key={x.id}><Link to={x.href}><span className="reorder-name">{x.name}</span><span className="reorder-qty"><strong>{num(x.quantity)}</strong> / {num(x.reorder_level)} {x.unit}</span><span className="track"><span className="fill warn grow-x" style={{ width: `${pct * 100}%` }}/></span></Link></li>; })}</ul>}
          <p className={balanced ? 'integrity-check' : 'integrity-check at-risk'}>{balanced ? <CheckCheck size={16}/> : <TriangleAlert size={16}/>}{balanced ? t('Books and stock reconcile', 'लेखा र मौज्दात मिलेको छ') : t('Books and stock do not reconcile. Ask your accountant to check the trial balance.', 'लेखा र मौज्दात मिलेको छैन। लेखापाललाई जाँच गर्न भन्नुहोस्।')}</p>
        </section>
      </div>;
    }}</QueryState></>;
}
