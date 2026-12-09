import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus } from 'lucide-react';
import { npr, type Contact, type Journal, type Summary } from './api';
import { DateText, useApp, useData } from './context';
import { Empty, MoveMoneyLink, PageHeading, QueryState } from './components';

type Method = 'cash' | 'qr';
export type Movement = { id: string; documentId: string; date: string; number: string; note: string; prefix: string; contactId: string | null; method: Method; amount: number };

// Document number prefixes (api/accounting.py PREFIX) in the words a shopkeeper would use.
const KINDS: Record<string, [string, string]> = {
  INV: ['Sale', 'बिक्री'], REC: ['Payment received', 'भुक्तानी प्राप्त'], PAY: ['Paid to supplier', 'आपूर्तिकर्तालाई भुक्तानी'],
  EXP: ['Expense', 'खर्च'], CN: ['Refund to customer', 'ग्राहकलाई फिर्ता'], PR: ['Refund from supplier', 'आपूर्तिकर्ताबाट फिर्ता'],
  OB: ['Starting balance', 'सुरु मौज्दात'], JV: ['Adjustment', 'समायोजन'],
};

/** One row per cash (1000) or QR/bank (1010) ledger line, newest first. A cash↔bank transfer gives two rows. */
export function toMovements(journals: Journal[]): Movement[] {
  const rows: Movement[] = [];
  for (const journal of journals) {
    const [number = '', ...rest] = journal.description.split(' ');
    const contactId = journal.entries.find(e => e.contact_id)?.contact_id ?? null;
    journal.entries.forEach((entry, i) => {
      if (entry.account !== '1000' && entry.account !== '1010') return;
      rows.push({ id: `${journal.id}-${i}`, documentId: journal.document_id, date: journal.date, number, note: rest.join(' '), prefix: number.split('-')[0], contactId, method: entry.account === '1000' ? 'cash' : 'qr', amount: Number(entry.debit) - Number(entry.credit) });
    });
  }
  return rows.sort((a, b) => b.date.localeCompare(a.date));
}

const PAGE = 50;

/** The default Accounting screen for shops: money in the drawer, money by QR or cheque, and what moved. */
export default function MoneyFlow() {
  const { t, me } = useApp();
  const summary = useData<Summary>('/reports/summary');
  const journals = useData<Journal[]>('/journals');
  const contacts = useData<Contact[]>('/contacts');
  const names = new Map((contacts.data ?? []).map(c => [c.id, c.name]));
  const [filter, setFilter] = useState<'all' | Method>('all');
  const [shown, setShown] = useState(PAGE);
  const s = summary.data;
  const healthy = !s || (s.checks.journal_balanced && s.checks.inventory_reconciled);
  const vat = me.company.vat_registered;
  const filters: ['all' | Method, string, string][] = [['all', 'All', 'सबै'], ['cash', 'Cash', 'नगद'], ['qr', 'QR & cheque', 'QR र चेक']];
  return <>
    <PageHeading title={t('Accounting', 'लेखा')} description={t('Money in and out of your shop.', 'तपाईंको पसलमा आएको र गएको पैसा।')} action={['Owner', 'Accountant'].includes(me.role) && <div className="heading-actions"><MoveMoneyLink/><Link className="button" to="/new/expense"><Plus size={17}/>{t('Record expense', 'खर्च लेख्नुहोस्')}</Link></div>}/>
    {!healthy && <div className="notice warning" role="status">{t('Your books need a check. Ask your accountant, or turn on Advanced accounting in Settings to review.', 'तपाईंको लेखा जाँच्नुपर्छ। लेखापाललाई सोध्नुहोस्, वा सेटिङमा विस्तृत लेखा खोलेर हेर्नुहोस्।')}</div>}
    <div className={'metric-row money-tiles' + (vat ? '' : ' three')}>
      <div className="metric"><span>{t('Cash in drawer', 'दराजमा नगद')}</span><strong>{npr(s?.cash_in_hand)}</strong><small>{t('Should match your till when you count it', 'गन्दा गल्लासँग मिल्नुपर्छ')}</small></div>
      <div className="metric"><span>{t('QR & cheque', 'QR र चेक')}</span><strong>{npr(s?.bank_received)}</strong><small>{t('received this month', 'यो महिना प्राप्त')}</small><small>{npr(s?.bank_paid)} {t('paid out', 'भुक्तानी गरियो')}</small><small className="money-source">{t('From payments recorded in Hisaab', 'हिसाबमा लेखिएका भुक्तानीबाट')}</small></div>
      <div className="metric"><span>{t('Spent this month', 'यो महिनाको खर्च')}</span><strong>{npr(s?.expenses)}</strong><small>{t('Rent, salaries and other expenses', 'भाडा, तलब र अन्य खर्च')}</small></div>
      {vat && <div className="metric"><span>{t('VAT collected this month', 'यो महिना उठेको VAT')}</span><strong>{npr(s?.vat_collected)}</strong><small>{t('Owed to IRD, before VAT on purchases', 'IRD लाई तिर्नुपर्ने, खरिदको VAT घटाउनुअघि')}</small></div>}
    </div>
    <section className="panel">
      <div className="panel-heading"><h2>{t('Money in and out', 'आएको र गएको पैसा')}</h2>
        <div className="segmented" role="group" aria-label={t('Show', 'देखाउनुहोस्')}>{filters.map(([key, en, ne]) => <button key={key} type="button" aria-pressed={filter === key} onClick={() => { setFilter(key); setShown(PAGE); }}>{t(en, ne)}</button>)}</div>
      </div>
      <QueryState query={journals}>{data => {
        const rows = toMovements(data).filter(x => filter === 'all' || x.method === filter);
        if (!rows.length) return <Empty title={t('Nothing recorded yet', 'केही लेखिएको छैन')} description={t('Sales and expenses you record appear here.', 'तपाईंले लेखेका बिक्री र खर्च यहाँ देखिन्छन्।')}/>;
        return <><ul className="money-list">{rows.slice(0, shown).map(row => <li key={row.id}><Link to={`/documents/${row.documentId}`}>
          <span className="money-date"><DateText value={row.date}/></span>
          <span className="money-what"><strong>{KINDS[row.prefix] ? t(...KINDS[row.prefix]) : row.number}{row.contactId && names.get(row.contactId) ? `, ${names.get(row.contactId)}` : ''}</strong><small>{row.number}{row.note ? ` ${row.note}` : ''}</small></span>
          <span className={'money-method ' + row.method}>{row.method === 'cash' ? t('Cash', 'नगद') : t('QR or cheque', 'QR वा चेक')}</span>
          <strong className={'money-amount numeric ' + (row.amount >= 0 ? 'in' : 'out')}>{row.amount >= 0 ? '+ ' : '− '}{npr(Math.abs(row.amount))}</strong>
        </Link></li>)}</ul>
        {rows.length > shown && <div className="money-more"><button type="button" className="button quiet" onClick={() => setShown(n => n + PAGE)}>{t('Show more', 'थप देखाउनुहोस्')}</button></div>}</>;
      }}</QueryState>
    </section>
  </>;
}
