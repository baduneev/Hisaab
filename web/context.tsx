import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { useQuery, type QueryClient } from '@tanstack/react-query';
import type { Me } from './api';
import { api } from './api';

type AppContext = { me: Me; language: 'en' | 'ne'; setLanguage: (value: 'en' | 'ne') => void; calendar: 'ad' | 'bs'; setCalendar: (value: 'ad' | 'bs') => void; theme: 'light' | 'dark'; setTheme: (value: 'light' | 'dark') => void; t: (english: string, nepali?: string) => string };
const Context = createContext<AppContext | null>(null);
export function AppProvider({ me, children }: { me: Me; children: ReactNode }) {
  const [language, setLanguage] = useState<'en' | 'ne'>(() => localStorage.getItem('hisaab.language') === 'ne' ? 'ne' : 'en');
  const [calendar, setCalendar] = useState<'ad' | 'bs'>(() => localStorage.getItem('hisaab.calendar') === 'bs' ? 'bs' : 'ad');
  useEffect(() => { localStorage.setItem('hisaab.language', language); document.documentElement.lang = language; }, [language]);
  useEffect(() => { localStorage.setItem('hisaab.calendar', calendar); }, [calendar]);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('hisaab.theme', theme); }, [theme]);
  return <Context.Provider value={{ me, language, setLanguage, calendar, setCalendar, theme, setTheme, t: (en, ne) => language === 'ne' && ne ? ne : en }}>{children}</Context.Provider>;
}
export function useApp() { const value = useContext(Context); if (!value) throw new Error('Missing application session'); return value; }
/* Refresh company data after a save. A first load still in flight would otherwise be
   reused by invalidateQueries, and its snapshot predates the save; cancel it first. */
export async function refreshCompany(cache: QueryClient, tenant: string) {
  await cache.cancelQueries({ queryKey: [tenant] });
  return cache.invalidateQueries({ queryKey: [tenant] });
}
export function useData<T>(path: string, enabled = true) { const { me } = useApp(); return useQuery({ queryKey: [me.tenant_id, path], queryFn: () => api<T>(path), enabled }); }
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
