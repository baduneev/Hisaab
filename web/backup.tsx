import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Download, FileSpreadsheet } from 'lucide-react';
import { ApiError, withWarehouse } from './api';
import { useApp } from './context';
import { Button, ErrorNotice, Modal } from './components';

/* Excel backups: a download button, and an optional file on this computer that Hisaab keeps
   overwriting while it is open (File System Access API: Chrome and Edge on desktop).
   The browser remembers the chosen file between visits; after a browser restart it asks
   for one click before Hisaab may write to it again. */

type Interval = 'hourly' | 'daily';
type Saved = { handle: FileHandle; name: string; interval: Interval; lastSaved?: number; lastAttempt?: number; lastError?: string };
type Status = 'off' | 'on' | 'saving' | 'paused' | 'error';
type FileHandle = FileSystemFileHandle & {
  queryPermission(options: { mode: 'readwrite' }): Promise<PermissionState>;
  requestPermission(options: { mode: 'readwrite' }): Promise<PermissionState>;
};
type Picker = (options: { suggestedName: string; types: { description: string; accept: Record<string, string[]> }[] }) => Promise<FileHandle>;

const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const EVERY: Record<Interval, number> = { hourly: 3_600_000, daily: 86_400_000 };
const RETRY_AFTER = 5 * 60_000; // after a failed save, wait before trying again
const supported = typeof window !== 'undefined' && 'showSaveFilePicker' in window;

/* --- IndexedDB: file handles can be stored there, not in localStorage --- */
function store<T>(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest): Promise<T> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('hisaab-backup', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('files');
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const request = run(open.result.transaction('files', mode).objectStore('files'));
      request.onsuccess = () => { resolve(request.result as T); open.result.close(); };
      request.onerror = () => { reject(request.error); open.result.close(); };
    };
  });
}
const load = (key: string) => store<Saved | undefined>('readonly', s => s.get(key));
const keep = (key: string, value: Saved) => store('readwrite', s => s.put(value, key));
const forget = (key: string) => store('readwrite', s => s.delete(key));

/* Today's date in Nepal (YYYY-MM-DD), whatever the computer's time zone: books and backups follow Nepal days. */
const nepalDate = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kathmandu', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());

/* The file name the server chose: the company's name and the Nepal day, so backups of different companies never share a name. */
function fileName(disposition: string | null) {
  const utf8 = disposition?.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8) { try { return decodeURIComponent(utf8[1]); } catch { /* fall through to the plain name */ } }
  return disposition?.match(/filename="([^"]+)"/i)?.[1] ?? `Hisaab backup ${nepalDate()}.xlsx`;
}

/* company: the account this backup is for. The server refuses if the browser is now signed in to another company,
   so a file kept up to date for one company is never overwritten with another company's books. */
async function fetchWorkbook(company: string, followView = false): Promise<{ blob: Blob; name: string }> {
  // The file kept up to date on this computer always holds every warehouse; only a download follows the warehouse being viewed.
  const path = `/exports/workbook?company=${encodeURIComponent(company)}`;
  const response = await fetch('/api/v1' + (followView ? withWarehouse(path) : path), { credentials: 'same-origin' });
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('hisaab:session-expired'));
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof body.detail === 'string' ? body.detail : `The backup couldn’t be prepared (error ${response.status}). Try again in a moment.`);
  }
  const blob = await response.blob();
  // Never overwrite a good backup with something that isn't a workbook (an error page, for example).
  if (!response.headers.get('content-type')?.startsWith(XLSX) || blob.size < 1000) throw new ApiError(502, 'The server didn’t send an Excel file. Your existing backup was left as it was.');
  return { blob, name: fileName(response.headers.get('content-disposition')) };
}

function describeWriteError(error: unknown) {
  const name = error instanceof DOMException ? error.name : '';
  if (name === 'NoModificationAllowedError' || name === 'InvalidStateError') return 'The file is open in another program, such as Excel. Close it and Hisaab will try again in a few minutes.';
  if (name === 'NotFoundError') return 'The file was moved or deleted. Stop updating, then choose the file again.';
  if (error instanceof ApiError) return error.message;
  return 'The backup couldn’t be saved. Hisaab will try again in a few minutes.';
}

type Backup = {
  canExport: boolean; supported: boolean; status: Status; saved?: Saved; error: string;
  start: (interval: Interval) => Promise<void>; resume: () => Promise<void>; saveNow: () => Promise<void>;
  setInterval: (interval: Interval) => Promise<void>; stop: () => Promise<void>;
};
const BackupContext = createContext<Backup | null>(null);
export const useBackup = () => useContext(BackupContext);

export function BackupProvider({ children }: { children: ReactNode }) {
  const { me } = useApp();
  const canExport = ['Owner', 'Accountant'].includes(me.role);
  const key = `${me.tenant_id}:${me.id}`;
  const [saved, setSaved] = useState<Saved>();
  const [status, setStatus] = useState<Status>('off');
  const [error, setError] = useState('');
  const busy = useRef(false);

  const write = useCallback(async (force: boolean) => {
    if (busy.current) return;
    busy.current = true;
    try {
      // One tab at a time; the others skip this round.
      const run = async () => {
        const current = await load(key);
        if (!current) return;
        const due = (current.lastSaved ?? 0) + EVERY[current.interval];
        const retryOk = !current.lastAttempt || Date.now() - current.lastAttempt > RETRY_AFTER || force;
        if (!force && (Date.now() < due || !retryOk)) { setSaved(current); return; }
        if (await current.handle.queryPermission({ mode: 'readwrite' }) !== 'granted') { setSaved(current); setStatus('paused'); return; }
        setStatus('saving');
        try {
          const { blob } = await fetchWorkbook(me.tenant_id);
          const writable = await current.handle.createWritable();
          await writable.write(blob);
          await writable.close();
          const next = { ...current, lastSaved: Date.now(), lastAttempt: undefined, lastError: undefined };
          await keep(key, next); setSaved(next); setStatus('on'); setError('');
        } catch (e) {
          const message = describeWriteError(e);
          const next = { ...current, lastAttempt: Date.now(), lastError: message };
          await keep(key, next); setSaved(next); setStatus('error'); setError(message);
        }
      };
      if (navigator.locks) await navigator.locks.request(`hisaab-backup-${key}`, { ifAvailable: true }, lock => lock ? run() : undefined);
      else await run();
    } finally { busy.current = false; }
  }, [key, me.tenant_id]);

  // Load the remembered file, then check every minute (and when the tab comes back) whether a backup is due.
  useEffect(() => {
    if (!canExport || !supported) return;
    let alive = true;
    load(key).then(async current => {
      if (!alive || !current) return;
      setSaved(current);
      const permission = await current.handle.queryPermission({ mode: 'readwrite' });
      setStatus(permission === 'granted' ? (current.lastError ? 'error' : 'on') : 'paused');
      setError(current.lastError ?? '');
      if (permission === 'granted') write(false);
    }).catch(() => undefined);
    // Runs in background tabs too (browsers slow timers there to about once a minute, which is enough).
    const timer = window.setInterval(() => write(false), 60_000);
    const onVisible = () => { if (document.visibilityState === 'visible') write(false); };
    document.addEventListener('visibilitychange', onVisible);
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener('visibilitychange', onVisible); };
  }, [canExport, key, write]);

  const value: Backup = {
    canExport, supported, status, saved, error,
    async start(interval) {
      const picker = (window as unknown as { showSaveFilePicker: Picker }).showSaveFilePicker;
      let handle: FileHandle;
      try {
        handle = await picker({ suggestedName: `Hisaab backup - ${me.company.name.replace(/[\\/:*?"<>|]+/g, ' ').trim()}.xlsx`, types: [{ description: 'Excel workbook', accept: { [XLSX]: ['.xlsx'] } }] });
      } catch { return; } // the person closed the file picker
      const next: Saved = { handle, name: handle.name, interval };
      await keep(key, next); setSaved(next); setStatus('on');
      await write(true);
    },
    async resume() {
      if (!saved) return;
      if (await saved.handle.requestPermission({ mode: 'readwrite' }) !== 'granted') return;
      setStatus('on');
      await write(false);
    },
    saveNow: () => write(true),
    async setInterval(interval) {
      if (!saved) return;
      const next = { ...saved, interval };
      await keep(key, next); setSaved(next);
      await write(false);
    },
    async stop() { await forget(key); setSaved(undefined); setStatus('off'); setError(''); },
  };
  return <BackupContext.Provider value={value}>{children}</BackupContext.Provider>;
}

const clock = (ms: number, t: ReturnType<typeof useApp>['t']) => {
  const when = new Date(ms), now = new Date();
  const time = when.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  if (when.toDateString() === now.toDateString()) return t(`today at ${time}`, `आज ${time} मा`);
  return `${when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}, ${time}`;
};

export function BackupButton() {
  const backup = useBackup();
  const { t } = useApp();
  const [open, setOpen] = useState(false);
  if (!backup?.canExport) return null;
  const attention = backup.status === 'paused' || backup.status === 'error';
  return <>
    <button type="button" className="button quiet backup-button" onClick={() => setOpen(true)} aria-haspopup="dialog">
      <FileSpreadsheet size={17}/>{t('Excel backup', 'एक्सेल ब्याकअप')}
      {attention && <span className="backup-flag">{backup.status === 'paused' ? t('Paused', 'रोकिएको') : t('Needs attention', 'हेर्नुहोस्')}</span>}
    </button>
    {open && <BackupDialog onClose={() => setOpen(false)}/>}
  </>;
}

function BackupDialog({ onClose }: { onClose: () => void }) {
  const backup = useBackup()!;
  const { t, me, warehouse } = useApp();
  const viewed = me.warehouses.find(w => w.id === warehouse)?.name;
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<unknown>(null);
  const [interval, chooseInterval] = useState<Interval>(backup.saved?.interval ?? 'hourly');
  const [working, setWorking] = useState(false);
  const act = async (fn: () => Promise<void>) => { setWorking(true); try { await fn(); } finally { setWorking(false); } };

  async function download() {
    setDownloading(true); setDownloadError(null);
    try {
      const { blob, name } = await fetchWorkbook(me.tenant_id, true);
      const url = URL.createObjectURL(blob);
      const link = Object.assign(document.createElement('a'), { href: url, download: name });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (error) { setDownloadError(error); } finally { setDownloading(false); }
  }

  const { saved, status } = backup;
  const every = (i: Interval) => i === 'hourly' ? t('every hour', 'हरेक घण्टा') : t('every 24 hours', 'हरेक २४ घण्टा');
  return <Modal title={t('Excel backup', 'एक्सेल ब्याकअप')} onClose={onClose}>
    <div className="backup-dialog">
      <section>
        <h3>{t('Download a copy now', 'अहिले प्रति डाउनलोड गर्नुहोस्')}</h3>
        <p>{t('One Excel file with every record and the main reports: contacts, products, stock, transactions and their lines, the journal, trial balance, profit and loss, balance sheet, receivables and payables.', 'सबै अभिलेख र मुख्य प्रतिवेदन एउटै एक्सेल फाइलमा।')}</p>
        {viewed && <p className="backup-note">{t(`You are viewing ${viewed}, so this download covers ${viewed} only. The file kept updated below always holds every warehouse.`, `तपाईं ${viewed} हेर्दै हुनुहुन्छ, त्यसैले यो डाउनलोडमा ${viewed} मात्र छ। तल अद्यावधिक राखिने फाइलमा सबै गोदाम हुन्छन्।`)}</p>}
        <ErrorNotice error={downloadError}/>
        <Button type="button" busy={downloading} onClick={download}>{!downloading && <Download size={17}/>}{downloading ? t('Preparing file…', 'फाइल तयार हुँदै…') : t('Download Excel file', 'एक्सेल फाइल डाउनलोड')}</Button>
      </section>

      <section>
        <h3>{t('Keep a file on this computer updated', 'यो कम्प्युटरमा फाइल अद्यावधिक राख्नुहोस्')}</h3>
        {!backup.supported ? <p className="muted">{t('Automatic updates work in Google Chrome or Microsoft Edge on a computer. In this browser, use Download Excel file.', 'स्वचालित अद्यावधिक कम्प्युटरको Chrome वा Edge मा मात्र चल्छ।')}</p>
        : !saved ? <>
          <p>{t('Choose a file once. While Hisaab is open in this browser, it replaces that file with a fresh backup on the schedule you pick.', 'एक पटक फाइल छान्नुहोस्। Hisaab खुला रहँदा तोकिएको समयमा फाइल नयाँ ब्याकअपले बदलिन्छ।')}</p>
          <fieldset className="backup-interval">
            <legend>{t('Update the file', 'फाइल अद्यावधिक')}</legend>
            {(['hourly', 'daily'] as const).map(i => <label key={i}><input type="radio" name="interval" checked={interval === i} onChange={() => chooseInterval(i)}/>{i === 'hourly' ? t('Every hour', 'हरेक घण्टा') : t('Every 24 hours', 'हरेक २४ घण्टा')}</label>)}
          </fieldset>
          <Button type="button" className="button quiet" busy={working} onClick={() => act(() => backup.start(interval))}>{t('Choose file and start', 'फाइल छानेर सुरु गर्नुहोस्')}</Button>
          <p className="backup-note">{t('The whole file is replaced each time, so keep your own edits in a copy. Updates stop while every Hisaab tab is closed and continue when you open it again.', 'हरेक पटक पूरै फाइल बदलिन्छ, आफ्नो सम्पादन छुट्टै प्रतिमा राख्नुहोस्।')}</p>
        </> : <>
          <p className="backup-state" role="status">
            {status === 'saving' ? t('Saving a fresh backup…', 'नयाँ ब्याकअप सुरक्षित हुँदै…')
              : <>{t('Updating', 'अद्यावधिक हुँदै')} <strong>{saved.name}</strong> {every(saved.interval)}.{saved.lastSaved ? <> {t('Last saved', 'अन्तिम पटक')} {clock(saved.lastSaved, t)}.</> : null}</>}
          </p>
          {status === 'paused' && <div className="notice warning">{t(`Paused. Your browser needs your OK to keep writing to ${saved.name}.`, `रोकिएको। ${saved.name} मा लेख्न ब्राउजरलाई तपाईंको अनुमति चाहिन्छ।`)}</div>}
          {status === 'error' && backup.error && <div className="notice error" role="alert">{backup.error}</div>}
          <div className="backup-actions">
            {status === 'paused'
              ? <Button type="button" busy={working} onClick={() => act(backup.resume)}>{t('Resume updates', 'अद्यावधिक फेरि सुरु')}</Button>
              : <Button type="button" className="button quiet" busy={working || status === 'saving'} onClick={() => act(backup.saveNow)}>{t('Save now', 'अहिले सुरक्षित')}</Button>}
            <label className="backup-select"><span className="sr-only">{t('How often', 'कति पटक')}</span>
              <select value={saved.interval} onChange={e => act(() => backup.setInterval(e.target.value as Interval))}>
                <option value="hourly">{t('Every hour', 'हरेक घण्टा')}</option><option value="daily">{t('Every 24 hours', 'हरेक २४ घण्टा')}</option>
              </select>
            </label>
            <button type="button" className="text-button" onClick={() => act(backup.stop)}>{t('Stop updating', 'अद्यावधिक बन्द')}</button>
          </div>
        </>}
      </section>
    </div>
  </Modal>;
}
