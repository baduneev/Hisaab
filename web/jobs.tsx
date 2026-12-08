import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, ChevronRight, Printer } from 'lucide-react';
import { api, npr, type Doc } from './api';
import { useApp, useData, refreshCompany } from './context';
import { Button, ErrorNotice, PageHeading, QueryState } from './components';

/** Job stages for made-to-order work. Named for a print shop but they fit any order that is produced, then handed over. */
export const STAGES = ['received', 'designing', 'printing', 'ready', 'delivered'] as const;
type Stage = typeof STAGES[number] | 'cancelled';
const stageLabel: Record<Stage, [string, string]> = {
  received: ['Received', 'प्राप्त'], designing: ['Designing', 'डिजाइन'], printing: ['In production', 'उत्पादनमा'],
  ready: ['Ready for pickup', 'लैजान तयार'], delivered: ['Delivered', 'हस्तान्तरण'], cancelled: ['Cancelled', 'रद्द'],
};

type JobDoc = Doc & { job_status?: string | null; delivery_date?: string | null };

/** Opens the A4 PDF in a hidden frame and sends it to the printer, so there is no download step. */
/* Prints the A4 invoice, or with ticket, the price-free job ticket for the production floor. */
export function PrintButton({ doc, primary = false, ticket = false }: { doc: Doc; primary?: boolean; ticket?: boolean }) {
  const { t } = useApp(); const frame = useRef<HTMLIFrameElement | null>(null);
  const [busy, setBusy] = useState(false); const [failed, setFailed] = useState(false);
  function print() {
    setBusy(true); setFailed(false);
    frame.current?.remove();
    const f = document.createElement('iframe');
    f.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
    f.src = `/api/v1/documents/${doc.id}/${ticket ? 'ticket' : 'pdf'}?inline=true`;
    f.onload = () => {
      setBusy(false);
      try { f.contentWindow?.focus(); f.contentWindow?.print(); }
      catch { setFailed(true); window.open(f.src, '_blank', 'noopener'); }
    };
    document.body.appendChild(f); frame.current = f;
    window.setTimeout(() => setBusy(false), 8000);
  }
  return <>
    <button type="button" className={primary ? 'button' : 'button quiet'} onClick={print} disabled={busy} aria-busy={busy}><Printer size={16}/>{busy ? t('Preparing…', 'तयार हुँदै…') : ticket ? t('Job ticket', 'काम टिकट') : t('Print (A4)', 'छाप्नुहोस् (A4)')}</button>
    {failed && <span className="muted">{t('Opened in a new tab; print from there.', 'नयाँ ट्याबमा खुल्यो; त्यहाँबाट छाप्नुहोस्।')}</span>}
  </>;
}

function dueText(t: (en: string, ne: string) => string, date: string | null | undefined, today: string) {
  if (!date) return null;
  const days = Math.round((Date.parse(date) - Date.parse(today)) / 86400000);
  if (days < 0) return { text: t(`${-days} day${days === -1 ? '' : 's'} late`, `${-days} दिन ढिला`), late: true };
  if (days === 0) return { text: t('Due today', 'आज दिनुपर्ने'), late: false };
  return { text: t(`Due in ${days} day${days === 1 ? '' : 's'}`, `${days} दिनमा`), late: false };
}

/** Job status on a sales invoice or quotation: a stage stepper and the promised delivery date. */
export function JobPanel({ doc }: { doc: JobDoc }) {
  const { t, me } = useApp(); const cache = useQueryClient();
  const [date, setDate] = useState(doc.delivery_date || '');
  const save = useMutation({
    mutationFn: (body: { status: Stage | null; delivery_date: string | null }) => api<Doc>(`/documents/${doc.id}/job`, { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: () => refreshCompany(cache, me.tenant_id),
  });
  if (!['sale', 'quotation'].includes(doc.kind)) return null;
  // Once a quotation becomes an invoice, the job is tracked on the invoice.
  if (doc.kind === 'quotation' && (doc as JobDoc & { converted_to?: unknown }).converted_to && !doc.job_status) return null;
  const canEdit = me.role !== 'Viewer';
  const status = (doc.job_status || null) as Stage | null;
  const at = status ? STAGES.indexOf(status as typeof STAGES[number]) : -1;
  const due = status && status !== 'delivered' && status !== 'cancelled' ? dueText(t, doc.delivery_date, me.today) : null;
  if (!status) return <section className="panel job-panel">
    <div className="panel-heading"><h2>{t('Job tracking', 'कामको ट्र्याकिङ')}</h2></div>
    <p className="muted">{t('Track this order through design, production and handover, with a promised delivery date.', 'डिजाइन, उत्पादन र हस्तान्तरणसम्म यो अर्डर ट्र्याक गर्नुहोस्।')}</p>
    {canEdit && <div className="job-start">
      <div className="field"><label htmlFor="job-date">{t('Promised delivery date', 'दिने मिति')}</label><input id="job-date" type="date" min={doc.date} value={date} onChange={e => setDate(e.target.value)}/></div>
      <Button busy={save.isPending} onClick={() => save.mutate({ status: 'received', delivery_date: date || null })}>{t('Start tracking as a job', 'कामको रूपमा ट्र्याक गर्नुहोस्')}</Button>
    </div>}
    <ErrorNotice error={save.error}/>
  </section>;
  const next = at >= 0 && at < STAGES.length - 1 ? STAGES[at + 1] : null;
  return <section className="panel job-panel">
    <div className="panel-heading"><h2>{t('Job status', 'कामको अवस्था')}</h2>{due && <span className={`job-due ${due.late ? 'late' : ''}`}><CalendarClock size={15}/>{due.text}</span>}</div>
    {status === 'cancelled' ? <p className="notice">{t('This job was cancelled.', 'यो काम रद्द गरियो।')}</p> :
      <ol className="job-steps">{STAGES.map((s, i) => <li key={s} className={i < at ? 'done' : i === at ? 'current' : ''} aria-current={i === at ? 'step' : undefined}>
        {canEdit && i !== at ? <button type="button" onClick={() => save.mutate({ status: s, delivery_date: date || null })} disabled={save.isPending}>{t(...stageLabel[s])}</button> : <span>{t(...stageLabel[s])}</span>}
      </li>)}</ol>}
    {canEdit && <div className="job-actions">
      {next && status !== 'cancelled' && <Button busy={save.isPending} onClick={() => save.mutate({ status: next, delivery_date: date || null })}>{t('Mark as', 'चिन्ह लगाउनुहोस्:')} {t(...stageLabel[next])}<ChevronRight size={16}/></Button>}
      <div className="field job-date"><label htmlFor="job-date2">{t('Delivery date', 'दिने मिति')}</label><input id="job-date2" type="date" min={doc.date} value={date} onChange={e => { setDate(e.target.value); save.mutate({ status, delivery_date: e.target.value || null }); }}/></div>
      {status !== 'cancelled' && status !== 'delivered'
        ? <button type="button" className="button quiet" onClick={() => { if (confirm(t('Cancel this job? The invoice itself is not changed.', 'यो काम रद्द गर्ने? बीजक परिवर्तन हुँदैन।'))) save.mutate({ status: 'cancelled', delivery_date: date || null }); }}>{t('Cancel job', 'काम रद्द')}</button>
        : <button type="button" className="button quiet" onClick={() => save.mutate({ status: 'received', delivery_date: date || null })}>{t('Reopen job', 'काम फेरि खोल्नुहोस्')}</button>}
    </div>}
    <ErrorNotice error={save.error}/>
  </section>;
}

/** All open jobs by stage, so the counter staff can see what is due and move work along. */
export default function JobsPage() {
  const { t, me } = useApp(); const cache = useQueryClient();
  const query = useData<JobDoc[]>('/documents?kind=sale,quotation&limit=1000');
  const products = useData<{ id: string; name: string }[]>('/products');
  const nameOf = (l: { name?: string; product_id?: string }) => l.name || products.data?.find(p => p.id === l.product_id)?.name || t('Item', 'वस्तु');
  const [showDone, setShowDone] = useState(false);
  const move = useMutation({
    mutationFn: ({ doc, status }: { doc: JobDoc; status: Stage }) => api<Doc>(`/documents/${doc.id}/job`, { method: 'PUT', body: JSON.stringify({ status, delivery_date: doc.delivery_date || null }) }),
    onSuccess: () => refreshCompany(cache, me.tenant_id),
  });
  const stages: Stage[] = showDone ? [...STAGES] : ['received', 'designing', 'printing', 'ready'];
  return <>
    <PageHeading title={t('Jobs', 'कामहरू')} description={t('Orders in progress, from received to handed over.', 'प्राप्त भएदेखि हस्तान्तरणसम्मका अर्डर।')}
      action={me.role !== 'Viewer' && <Link className="button" to="/new/sale">{t('New job invoice', 'नयाँ काम बीजक')}</Link>}/>
    <label className="check-row jobs-toggle"><input type="checkbox" checked={showDone} onChange={e => setShowDone(e.target.checked)}/><span>{t('Show delivered jobs', 'हस्तान्तरण भएका पनि देखाउनुहोस्')}</span></label>
    <ErrorNotice error={move.error}/>
    <QueryState query={query}>{docs => {
      const jobs = docs.filter(d => d.job_status && d.status !== 'void');
      if (!jobs.length) return <section className="panel empty-jobs"><h2>{t('No jobs yet', 'अहिलेसम्म काम छैन')}</h2><p>{t('Open any sales invoice or quotation and choose “Start tracking as a job”. It will show up here by stage.', 'कुनै बीजक वा मूल्य प्रस्ताव खोलेर “कामको रूपमा ट्र्याक गर्नुहोस्” छान्नुहोस्।')}</p><Link className="button quiet" to="/sales">{t('Go to Sales', 'बिक्रीमा जानुहोस्')}</Link></section>;
      return <div className="job-board">{stages.map(stage => {
        const list = jobs.filter(j => j.job_status === stage).sort((a, b) => (a.delivery_date || '9999').localeCompare(b.delivery_date || '9999'));
        const next = STAGES[STAGES.indexOf(stage as typeof STAGES[number]) + 1];
        return <section key={stage} className="job-column" aria-label={t(...stageLabel[stage])}>
          <h2>{t(...stageLabel[stage])} <span className="job-count">{list.length}</span></h2>
          {list.map(j => { const due = stage !== 'delivered' ? dueText(t, j.delivery_date, me.today) : null; return <article key={j.id} className="job-card">
            <Link to={`/documents/${j.id}`} className="job-title"><strong>{j.contact_name || t('Walk-in customer', 'पैदल ग्राहक')}</strong><span>{j.number || t('Draft', 'मस्यौदा')}</span></Link>
            <p className="job-items">{(j.payload.lines as { name?: string; product_id?: string; description?: string; quantity: string }[] | undefined || []).slice(0, 2).map(l => `${nameOf(l)}${l.description ? ` (${l.description})` : ''}`).join(', ')}</p>
            <div className="job-meta">{due ? <span className={`job-due ${due.late ? 'late' : ''}`}>{due.text}</span> : <span className="muted">{j.delivery_date ? j.delivery_date : t('No delivery date', 'मिति छैन')}</span>}<span>{npr(j.total)}{Number(j.outstanding) > 0 && <small> · {t('due', 'बाँकी')} {npr(j.outstanding)}</small>}</span></div>
            {next && me.role !== 'Viewer' && <button type="button" className="button quiet job-next" disabled={move.isPending} onClick={() => move.mutate({ doc: j, status: next })}>{t('Move to', 'सार्नुहोस्:')} {t(...stageLabel[next])}<ChevronRight size={15}/></button>}
          </article>; })}
          {!list.length && <p className="muted job-empty">{t('Nothing here', 'केही छैन')}</p>}
        </section>;
      })}</div>;
    }}</QueryState>
  </>;
}

type QuoteDoc = Omit<Doc, "advance_paid" | "converted_to"> & { advance_paid?: string | null; converted_to?: { id: string; number: string | null; status: string } | null };

/** On a quotation: turn it into an invoice and take advance payments. On an invoice: show the quotation it came from. */
export function QuoteLinks({ doc: raw }: { doc: Doc }) {
  const doc = raw as unknown as QuoteDoc;
  const { t, me } = useApp();
  const source = useData<Doc>(`/documents/${doc.reference_id}`, doc.kind === 'sale' && !!doc.reference_id);
  if (doc.kind === 'sale') {
    if (!source.data || source.data.kind !== 'quotation') return null;
    return <p className="quote-origin">{t('Made from quotation', 'मूल्य प्रस्तावबाट बनेको')} <Link to={`/documents/${source.data.id}`}>{source.data.number || t('Draft', 'मस्यौदा')}</Link></p>;
  }
  if (doc.kind !== 'quotation') return null;
  const canSell = ['Owner', 'Accountant', 'Sales'].includes(me.role);
  const advance = Number(doc.advance_paid || 0);
  const invoice = doc.converted_to;
  return <section className="panel quote-panel">
    <div className="quote-facts">
      <div><span>{t('Quoted', 'प्रस्तावित')}</span><strong>{npr(doc.total)}</strong></div>
      <div><span>{t('Advance received', 'अग्रिम प्राप्त')}</span><strong>{npr(advance)}</strong></div>
      <div><span>{t('Still to collect', 'उठाउन बाँकी')}</span><strong>{npr(Math.max(0, Number(doc.total) - advance))}</strong></div>
    </div>
    {invoice
      ? <p className="quote-done">{t('Converted to invoice', 'बीजकमा बदलियो')} <Link to={`/documents/${invoice.id}`}>{invoice.number || t('Draft invoice', 'मस्यौदा बीजक')}</Link>{invoice.status === 'draft' && <> · {t('post it to apply the advance', 'अग्रिम मिलाउन पोस्ट गर्नुहोस्')}</>}</p>
      : canSell && <div className="quote-actions">
        <Link className="button" to={`/new/sale?quote=${doc.id}`}>{t('Convert to invoice', 'बीजकमा बदल्नुहोस्')}</Link>
        <Link className="button quiet" to={`/new/receipt?advance=${doc.id}`}>{t('Record advance payment', 'अग्रिम भुक्तानी लिनुहोस्')}</Link>
      </div>}
    {invoice && canSell && <div className="quote-actions"><Link className="button quiet" to={`/new/receipt?advance=${doc.id}`}>{t('Record another payment', 'अर्को भुक्तानी लिनुहोस्')}</Link></div>}
  </section>;
}
