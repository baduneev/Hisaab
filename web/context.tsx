import { createContext, useContext, useEffect, useLayoutEffect, useState, type ReactNode } from 'react';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import type { Me } from './api';
import { api, setViewingWarehouse } from './api';

type AppContext = { me: Me; language: 'en' | 'ne'; setLanguage: (value: 'en' | 'ne') => void; calendar: 'ad' | 'bs'; setCalendar: (value: 'ad' | 'bs') => void; theme: 'light' | 'dark'; themeChoice: ThemeChoice; setTheme: (value: ThemeChoice) => void; warehouse: string; setWarehouse: (id: string) => void; t: (english: string, nepali?: string) => string };
export type ThemeChoice = 'light' | 'dark' | 'system';
const systemDark = () => typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches;
const Context = createContext<AppContext | null>(null);
export function AppProvider({ me, children }: { me: Me; children: ReactNode }) {
  const [language, setLanguage] = useState<'en' | 'ne'>(() => localStorage.getItem('hisaab.language') === 'ne' ? 'ne' : 'en');
  const [calendar, setCalendar] = useState<'ad' | 'bs'>(() => localStorage.getItem('hisaab.calendar') === 'bs' ? 'bs' : 'ad');
  // Owner and Accountant choose which warehouse to view ('' = all). Staff with a warehouse are held to
  // theirs by the server, so they send nothing. A saved choice for a warehouse that no longer exists is dropped.
  const cache = useQueryClient();
  const storeKey = 'hisaab.warehouse.' + me.id;
  const choose = (id: string) => me.warehouse_id || !me.warehouses.some(w => w.id === id) ? '' : id;
  const [chosen, setChosen] = useState(() => choose(localStorage.getItem(storeKey) ?? ''));
  // A saved or current choice that is no longer one of this company's warehouses (deleted, user reassigned,
  // another user signed in) falls back to all warehouses and is forgotten.
  const warehouse = choose(chosen);
  // Layout effects run before any child starts fetching, so the first requests already carry the choice.
  useLayoutEffect(() => { setViewingWarehouse(warehouse); }, [warehouse]);
  useEffect(() => { if (chosen !== warehouse) { localStorage.removeItem(storeKey); setChosen(warehouse); } }, [chosen, warehouse, storeKey]);
  const setWarehouse = (id: string) => {
    if (id === warehouse) return;
    setViewingWarehouse(id);
    if (id) localStorage.setItem(storeKey, id); else localStorage.removeItem(storeKey);
    cache.removeQueries({ predicate: query => query.queryKey[0] !== 'me' });
    setChosen(id);
  };
  useEffect(() => { localStorage.setItem('hisaab.language', language); document.documentElement.lang = language; }, [language]);
  useEffect(() => { localStorage.setItem('hisaab.calendar', calendar); }, [calendar]);
  // Light, dark, or follow the device. "system" re-applies when the device setting changes.
  const [themeChoice, setTheme] = useState<ThemeChoice>(() => { const saved = localStorage.getItem('hisaab.theme'); return saved === 'light' || saved === 'dark' ? saved : 'system'; });
  const [deviceDark, setDeviceDark] = useState(systemDark);
  useEffect(() => { if (typeof matchMedia !== 'function') return; const query = matchMedia('(prefers-color-scheme: dark)'); const update = () => setDeviceDark(query.matches); query.addEventListener('change', update); return () => query.removeEventListener('change', update); }, []);
  const theme = themeChoice === 'system' ? (deviceDark ? 'dark' : 'light') : themeChoice;
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('hisaab.theme', themeChoice); }, [theme, themeChoice]);
  return <Context.Provider value={{ me, language, setLanguage, calendar, setCalendar, theme, themeChoice, setTheme, warehouse, setWarehouse, t: (en, ne) => language === 'ne' && ne ? ne : en }}>{children}</Context.Provider>;
}
/** True when the Owner turned on Advanced accounting; simple screens are the default. */
export function useAdvanced() { return useApp().me.company.advanced_accounting === true; }
export function useApp() { const value = useContext(Context); if (!value) throw new Error('Missing application session'); return value; }
/* Refresh company data after a save. A first load still in flight would otherwise be
   reused by invalidateQueries, and its snapshot predates the save; cancel it first. */
export async function refreshCompany(cache: QueryClient, tenant: string) {
  await cache.cancelQueries({ queryKey: [tenant] });
  return cache.invalidateQueries({ queryKey: [tenant] });
}
export function useData<T>(path: string, enabled = true) { const { me, warehouse } = useApp(); return useQuery({ queryKey: [me.tenant_id, path, warehouse], queryFn: () => api<T>(path), enabled }); }
const bsMonths = { en: ['Baisakh', 'Jestha', 'Asar', 'Shrawan', 'Bhadra', 'Asoj', 'Kartik', 'Mangsir', 'Poush', 'Magh', 'Falgun', 'Chaitra'], ne: ['बैशाख', 'जेठ', 'असार', 'साउन', 'भदौ', 'असोज', 'कात्तिक', 'मंसिर', 'पुस', 'माघ', 'फागुन', 'चैत'] };
/* "2083-08-23" -> "23 Mangsir 2083" (or "23 मंसिर 2083"). */
export function bsLabel(bs: string, language: 'en' | 'ne', withYear = true) { const [y, m, d] = bs.split('-').map(Number); return `${d} ${bsMonths[language][m - 1]}${withYear ? ` ${y}` : ''}`; }
const adShort = (iso: string) => new Date(iso + 'T12:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
/* Short day labels for chart axes that follow the AD/BS switch. One request covers the whole range;
   AD labels show while the BS dates load. */
export function useDayLabels(start?: string, end?: string) {
  const { calendar, language } = useApp();
  const { data } = useData<{ days: Record<string, string> }>(`/calendar/range?start=${start}&end=${end}`, calendar === 'bs' && !!start && !!end && start <= end);
  return (iso: string) => { const bs = calendar === 'bs' ? data?.days[iso] : undefined; return bs ? bsLabel(bs, language, false) : adShort(iso); };
}
export function DateText({ value }: { value: string | null | undefined }) {
  const { calendar, language } = useApp();
  const { data } = useData<{ bs: string }>(`/calendar?date=${value?.slice(0, 10)}`, calendar === 'bs' && !!value);
  if (!value) return <span aria-label="No date">-</span>;
  return <time dateTime={value}>{calendar === 'bs' ? data ? bsLabel(data.bs, language) : '…' : new Intl.DateTimeFormat('en-GB', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Kathmandu' }).format(new Date(value.slice(0, 10) + 'T12:00:00+05:45'))}</time>;
}
