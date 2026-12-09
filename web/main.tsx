import React, { Component, Suspense, lazy, useEffect, useRef, useState, type ReactElement, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BarChart3, BookOpen, Boxes, ChevronDown, ClipboardList, CircleHelp, FileText, LayoutDashboard, LogOut, Menu, Moon, Search, Settings as SettingsIcon, ShoppingBag, Sparkles, Sun, Users, WifiOff, X } from 'lucide-react';
import { api, send, ApiError, type AuthOptions, type Me } from './api';
import { AppProvider, useApp } from './context';
import { Button, ErrorNotice, Field, Loading, Success } from './components';
import { PageSkeleton, TopProgress, track } from './progress';
import { humanCheckHeaders, prepareHumanCheck } from './humancheck';
import { Overview } from './overview';
import { BackupProvider } from './backup';
import '@fontsource-variable/plus-jakarta-sans/index.css';
import '@fontsource-variable/anek-devanagari/standard.css';
import './style.css';

// Page code loaders. Hovering or focusing a menu link starts the download early,
// and every page is fetched in the background once the app is idle.
const pages = {
  transactions: () => import('./transactions'), contacts: () => import('./contacts'), inventory: () => import('./inventory'),
  accounting: () => import('./accounting'), reports: () => import('./reports'), insights: () => import('./insights'),
  settings: () => import('./settings'), search: () => import('./search'), jobs: () => import('./jobs'),
};
const routeChunk: Record<string, () => Promise<unknown>> = { '/sales': pages.transactions, '/purchases': pages.transactions, '/contacts': pages.contacts, '/inventory': pages.inventory, '/jobs': pages.jobs, '/accounting': pages.accounting, '/reports': pages.reports, '/insights': pages.insights, '/settings': pages.settings };
const prefetchRoute = (path: string) => { routeChunk[path]?.().catch(() => undefined); };
const Transactions = lazy(() => track(pages.transactions()));
const Contacts = lazy(() => track(pages.contacts()));
const Inventory = lazy(() => track(pages.inventory()));
const JobsPage = lazy(() => track(pages.jobs()));
const Accounting = lazy(() => track(pages.accounting()));
const Reports = lazy(() => track(pages.reports()));
const InsightsPage = lazy(() => track(pages.insights()));
const SettingsPage = lazy(() => track(pages.settings()));
const SearchPage = lazy(() => track(pages.search()));
const client = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, gcTime: 15 * 60_000, placeholderData: (previous: unknown) => previous, retry: (count, error) => !(error instanceof ApiError && [401, 403, 404].includes(error.status)) && count < 2, refetchOnWindowFocus: false }, mutations: { retry: false } } });

function Credit() {
  return <span className="credit">Built with <svg className="credit-heart" viewBox="0 0 16 16" width="12" height="12" role="img" aria-label="love"><path d="M8 14.2 2.3 8.6A3.4 3.4 0 0 1 7.1 3.8L8 4.7l.9-.9a3.4 3.4 0 0 1 4.8 4.8Z" fill="currentColor"/></svg> by <a href="https://techsangi.com.np" target="_blank" rel="noopener">Tech Sangi</a></span>;
}

function Brand() { return <Link to="/" className="brand" aria-label="Hisaab home"><img src="/hisaab.svg" alt="" width="35" height="35"/><span>hisaab<span className="brand-period">.</span></span></Link>; }

/* Signature: the double rule an accountant draws under a total once the books balance.
   It draws itself once per visit; moving between sign-in steps doesn't replay it. */
let ruleDrawn = false;
function AuthLayout({ children }: { children: ReactNode }) {
  const [draw] = useState(() => { const first = !ruleDrawn; ruleDrawn = true; return first; });
  return <main className="signin">
    <header className="signin-top"><Brand/></header>
    <section className="signin-story">
      <h1>Your business,<br/>in balance.</h1>
      <span className={`balance-rule${draw ? ' draw' : ''}`} aria-hidden="true"/>
      <p>Sales, stock and ledgers for Nepal’s businesses, kept in one set of books.</p>
      <p lang="ne" className="signin-ne">हरेक कारोबारको हिसाब।</p>
    </section>
    <section className="signin-card" aria-labelledby="signin-title">{children}</section>
    <footer className="signin-foot"><span>Made for the way Nepal does business.</span><Credit/></footer>
  </main>;
}

/* Moves focus to the card's heading whenever the card changes, so screen readers announce the new step. */
function useHeadingFocus(step: string) {
  const ref = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } ref.current?.focus(); }, [step]);
  return ref;
}

type AuthView = 'signin' | 'register' | 'forgot' | 'sent';
type AuthState = { view?: 'forgot'; reset?: string } | null;

function SignIn({ expired }: { expired: boolean }) {
  const options = useQuery({ queryKey: ['auth-options'], queryFn: () => api<AuthOptions>('/auth/options'), staleTime: Infinity });
  const canRegister = options.data?.registration_enabled === true;
  const arrival = useLocation().state as AuthState;
  const [view, setView] = useState<AuthView>(arrival?.view === 'forgot' ? 'forgot' : 'signin');
  const [email, setEmail] = useState(arrival?.reset ?? '');
  const [notice, setNotice] = useState(arrival?.reset ? 'Password changed. Sign in with your new password.' : '');
  const [minutes, setMinutes] = useState(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const heading = useHeadingFocus(view);
  const register = canRegister && view === 'register';
  const go = (next: AuthView) => { setView(next); setError(null); setNotice(''); };
  useEffect(() => { prepareHumanCheck(); }, []);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError(null); setNotice('');
    const data = Object.fromEntries(new FormData(e.currentTarget).entries());
    // Honeypot: a field people never see. Only form-filling bots put anything in it.
    const trap = data.company_url; delete data.company_url;
    if (trap) { setBusy(false); setError(new Error('Email or password is incorrect')); return; }
    // The invisible bot check; one automatic retry if its proof expired.
    const guarded = async <T,>(path: string, body: unknown) => {
      try { return await send<T>(path, body, await humanCheckHeaders()); }
      catch (failure) { if (failure instanceof ApiError && failure.status === 428) return send<T>(path, body, await humanCheckHeaders()); throw failure; }
    };
    try {
      if (view === 'forgot') {
        const sent = await guarded<{ minutes: number }>('/auth/password-reset', { email });
        setMinutes(sent.minutes); setView('sent');
        return;
      }
      const me = await guarded<Me>(register ? '/auth/register' : '/auth/login', data);
      client.removeQueries({ predicate: query => query.queryKey[0] !== 'me' });
      client.setQueryData(['me'], me);
      window.dispatchEvent(new Event('hisaab:signed-in'));
    } catch (error) { setError(error); } finally { setBusy(false); }
  }

  const emailField = <Field label="Email address" name="email" type="email" autoComplete="username" inputMode="email" spellCheck={false} required value={email} onChange={e => setEmail(e.target.value)}/>;

  if (view === 'sent') return <AuthLayout>
    <h2 id="signin-title" ref={heading} tabIndex={-1}>Check your email</h2>
    <p className="signin-lede">If an account uses <strong>{email}</strong>, we’ve sent it a link to choose a new password. The link works once, for {minutes} minutes.</p>
    <p className="signin-help">Nothing after a few minutes? Check your spam folder. Staff without access to that inbox can ask their company’s Owner to reset the password.</p>
    <Button type="button" className="button" onClick={() => go('signin')}>Back to sign in</Button>
    <p className="signin-switch">Wrong address? <button type="button" className="text-button" onClick={() => go('forgot')}>Use a different email</button></p>
  </AuthLayout>;

  if (view === 'forgot') return <AuthLayout>
    <h2 id="signin-title" ref={heading} tabIndex={-1}>Reset your password</h2>
    <p className="signin-lede">Enter the email address you sign in with. We’ll send you a link to choose a new password.</p>
    <form onSubmit={submit}><input className="hp-field" type="text" name="company_url" tabIndex={-1} autoComplete="off" aria-hidden="true"/>
      {emailField}
      <ErrorNotice error={error}/>
      <Button type="submit" busy={busy}>{busy ? 'Sending link…' : 'Send reset link'}</Button>
    </form>
    <p className="signin-switch">Remembered it? <button type="button" className="text-button" onClick={() => go('signin')}>Back to sign in</button></p>
  </AuthLayout>;

  return <AuthLayout>
    <h2 id="signin-title" ref={heading} tabIndex={-1}>{register ? 'Create your workspace' : 'Sign in'}</h2>
    {register && <p className="signin-lede">An independent workspace for your company.</p>}
    {expired && <div className="notice warning" role="status">Your session ended. Sign in again to recover your drafts.</div>}
    {notice && <Success>{notice}</Success>}
    <form onSubmit={submit}><input className="hp-field" type="text" name="company_url" tabIndex={-1} autoComplete="off" aria-hidden="true"/>
      {register && <><Field label="Company name" name="company" autoComplete="organization" required minLength={2}/><Field label="Your name" name="name" autoComplete="name" required minLength={2}/></>}
      {emailField}
      <PasswordField id="signin-password" label="Password" autoComplete={register ? 'new-password' : 'current-password'} minLength={register ? 12 : undefined} hint={register ? 'Use at least 12 characters.' : undefined}/>
      {!register && <p className="signin-forgot"><button type="button" className="text-button" onClick={() => go('forgot')}>Forgot password?</button></p>}
      <ErrorNotice error={error}/>
      <Button type="submit" busy={busy}>{busy ? (register ? 'Creating workspace…' : 'Signing in…') : (register ? 'Create workspace' : 'Sign in')}</Button>
    </form>
    {canRegister && <p className="signin-switch">{register ? 'Already have a workspace?' : 'New to Hisaab?'} <button type="button" className="text-button" onClick={() => go(register ? 'signin' : 'register')}>{register ? 'Sign in' : 'Create a workspace'}</button></p>}
  </AuthLayout>;
}

/* Opened from the reset email. The token arrives in the URL fragment and is removed from the address bar at once. */
function ResetPassword() {
  const navigate = useNavigate();
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '');
  useEffect(() => { if (window.location.hash) navigate('/reset-password', { replace: true }); }, [navigate]);
  const check = useQuery({ queryKey: ['reset-check', token], queryFn: () => send<{ email: string }>('/auth/password-reset/check', { token }), enabled: token.length >= 20, retry: false, staleTime: Infinity, gcTime: 0 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const status = token.length < 20 || check.isError ? 'invalid' : check.isPending ? 'checking' : 'ready';
  const heading = useHeadingFocus(status);
  const requestNew = <Button type="button" className="button" onClick={() => navigate('/', { replace: true, state: { view: 'forgot' } })}>Request a new link</Button>;

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError(null);
    const password = String(new FormData(e.currentTarget).get('password') ?? '');
    try {
      const done = await send<{ email: string }>('/auth/password-reset/confirm', { token, password });
      // Every session ended, including one in this browser: start over from a signed-out state.
      client.removeQueries({ predicate: query => query.queryKey[0] !== 'me' });
      navigate('/', { replace: true, state: { reset: done.email } });
      await client.resetQueries({ queryKey: ['me'] });
    } catch (error) { setError(error); setBusy(false); }
  }

  if (status === 'checking') return <AuthLayout><h2 id="signin-title" ref={heading} tabIndex={-1}>Choose a new password</h2><p className="signin-lede" role="status">Checking your reset link…</p></AuthLayout>;
  if (status === 'invalid') return <AuthLayout>
    <h2 id="signin-title" ref={heading} tabIndex={-1}>This link can’t be used</h2>
    <p className="signin-lede">{check.error instanceof ApiError && check.error.status === 429 ? check.error.message : 'Reset links work once, for a limited time. This one has expired, was already used, or was copied incompletely.'}</p>
    {requestNew}
    <p className="signin-switch"><Link className="text-button" to="/" replace>Back to sign in</Link></p>
  </AuthLayout>;
  const expiredLink = error instanceof ApiError && error.status === 400;
  return <AuthLayout>
    <h2 id="signin-title" ref={heading} tabIndex={-1}>Choose a new password</h2>
    <p className="signin-lede">For <strong>{check.data?.email}</strong>. You’ll be signed out on every device and can then sign in with the new password.</p>
    <form onSubmit={submit}>
      <input type="email" name="username" autoComplete="username" value={check.data?.email ?? ''} readOnly hidden/>
      <PasswordField id="reset-password" label="New password" autoComplete="new-password" minLength={12} hint="Use at least 12 characters."/>
      <ErrorNotice error={error}/>
      {expiredLink ? requestNew : <Button type="submit" busy={busy}>{busy ? 'Saving…' : 'Save new password'}</Button>}
    </form>
  </AuthLayout>;
}

function PasswordField({ id, label, autoComplete, minLength, hint }: { id: string; label: string; autoComplete: string; minLength?: number; hint?: string }) {
  const [shown, setShown] = useState(false);
  return <div className="field password-field">
    <label htmlFor={id}>{label}</label>
    <div className="password-input"><input id={id} name="password" type={shown ? 'text' : 'password'} autoComplete={autoComplete} required minLength={minLength} aria-describedby={hint ? `${id}-hint` : undefined}/><button type="button" className="text-button" aria-controls={id} aria-label={shown ? 'Hide password' : 'Show password'} aria-pressed={shown} onClick={() => setShown(!shown)}>{shown ? 'Hide' : 'Show'}</button></div>
    {hint && <small id={`${id}-hint`}>{hint}</small>}
  </div>;
}

/* Nepal's fiscal year starts on 1 Shrawan (mid-July), so BS 2083/84 runs from July 2026 to July 2027. */
const fiscalLabel = (bs: string, calendar: 'ad' | 'bs') => {
  const start = Number(bs.split('/')[0]) - 57;
  return calendar === 'bs' || !Number.isFinite(start) ? bs : `${start}/${String(start + 1).slice(-2)}`;
};
const initials = (name: string) => name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toUpperCase();

const books = ['/accounting', '/reports', '/insights'];

const nav = [
  ['/', 'Overview', 'अवलोकन', LayoutDashboard], ['/sales', 'Sales', 'बिक्री', FileText], ['/jobs', 'Jobs', 'कामहरू', ClipboardList], ['/purchases', 'Purchases', 'खरिद', ShoppingBag], ['/contacts', 'Contacts', 'सम्पर्क', Users], ['/inventory', 'Inventory', 'मौज्दात', Boxes], ['/accounting', 'Accounting', 'लेखा', BookOpen], ['/reports', 'Reports', 'प्रतिवेदन', BarChart3], ['/insights', 'Insights', 'अन्तर्दृष्टि', Sparkles],
] as const;

/* Shown once to the Owner after the upgrade: where older entries without a warehouse were put. */
function WarehouseNotice() {
  const { me, t } = useApp(); const cache = useQueryClient();
  const dismiss = useMutation({ mutationFn: () => send<Me>('/company/warehouse-notice/dismiss'), onSuccess: data => cache.setQueryData(['me'], data) });
  const notice = me.warehouse_notice;
  if (!notice) return null;
  return <div className="notice info" role="status">
    <p>{t(`Older payments and expenses that didn't say where they happened were put in ${notice.warehouse}. You can move money with Move money between warehouses.`, `कहाँ भएको भनी नलेखिएका पुराना भुक्तानी र खर्चहरू ${notice.warehouse} मा राखिएका छन्। रकम सार्न “गोदामबीच रकम सार्नुहोस्” प्रयोग गर्नुहोस्।`)}</p>
    <ErrorNotice error={dismiss.error}/>
    <Button type="button" className="button quiet" busy={dismiss.isPending} onClick={() => dismiss.mutate()}>{t('Got it', 'बुझेँ')}</Button>
  </div>;
}

function Shell() {
  const { me, t, language, setLanguage, calendar, setCalendar, theme, setTheme, warehouse, setWarehouse } = useApp();
  const [mobile, setMobile] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [search, setSearch] = useState('');
  const location = useLocation(); const navigate = useNavigate();
  const closeRef = useRef<HTMLButtonElement>(null); const moreRef = useRef<HTMLButtonElement>(null); const wasOpen = useRef(false);
  useEffect(() => { wasOpen.current = false; setMobile(false); window.scrollTo(0, 0); }, [location.pathname]);
  useEffect(() => {
    if (mobile) { wasOpen.current = true; closeRef.current?.focus(); const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobile(false);
      if (e.key !== 'Tab') return;
      const items = [...document.querySelectorAll<HTMLElement>('.sidebar.mobile-open a, .sidebar.mobile-open button')];
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey); }
    if (wasOpen.current) { wasOpen.current = false; moreRef.current?.focus(); }
  }, [mobile]);
  useEffect(() => {
    const warm = () => Object.values(pages).forEach(load => load().catch(() => undefined));
    const idle = (window as Window & { requestIdleCallback?: (cb: () => void) => number }).requestIdleCallback;
    const id = idle ? idle(warm) : window.setTimeout(warm, 1500);
    return () => { if (!idle) window.clearTimeout(id); };
  }, []);
  useEffect(() => { const update = () => setOnline(navigator.onLine); window.addEventListener('online', update); window.addEventListener('offline', update); return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update); }; }, []);
  const finance = ['Owner', 'Accountant', 'Viewer'].includes(me.role);
  const allowed = nav.filter(([path]) => finance || !['/', '/accounting', '/reports', '/insights', ...(me.role === 'Warehouse' ? ['/sales', '/jobs', '/contacts'] : ['/purchases'])].includes(path));
  // Pages outside a role's menu send people to their own start page instead of a refusal.
  const home = finance ? '/' : me.role === 'Warehouse' ? '/inventory' : '/sales';
  const guard = (path: string, element: ReactElement) => allowed.some(([p]) => p === path) ? element : <Navigate to={home} replace/>;
  const tabs = allowed.filter(([path]) => ['/', '/sales', '/purchases', '/contacts', '/inventory'].includes(path)).slice(0, 4);
  return <div className="app-shell"><TopProgress/><a className="skip-link" href="#main">{t('Skip to content', 'मुख्य सामग्रीमा जानुहोस्')}</a><aside className={`sidebar ${mobile ? 'mobile-open' : ''}`}><div className="sidebar-brand"><Brand/><button ref={closeRef} className="icon-button mobile-only" aria-label="Close navigation" onClick={() => setMobile(false)}><X size={20}/></button></div><Link className="workspace" to="/settings?tab=company" onClick={() => setMobile(false)} title={t('Company settings', 'कम्पनी सेटिङ')}><div className="workspace-avatar" aria-hidden="true">{initials(me.company.name)}</div><div><strong>{me.company.name}</strong><span>{t('Company settings', 'कम्पनी सेटिङ')}</span></div></Link><nav aria-label="Main navigation">{[[t('Menu', 'मेनु'), allowed.filter(([p]) => !books.includes(p))], [t('Books', 'लेखा'), allowed.filter(([p]) => books.includes(p))]].map(([label, items]) => (items as typeof allowed).length > 0 && <div className="nav-group" key={label as string}><p className="nav-group-label">{label as string}</p>{(items as typeof allowed).map(([path, en, ne, Icon]) => <NavLink key={path} to={path} end={path === '/'} onMouseEnter={() => prefetchRoute(path)} onFocus={() => prefetchRoute(path)} onTouchStart={() => prefetchRoute(path)}><Icon size={19} strokeWidth={1.8}/><span>{t(en, ne)}</span>{path === '/insights' && <span className="nav-label">AI</span>}</NavLink>)}</div>)}</nav><div className="sidebar-bottom"><Link to="/settings"><SettingsIcon size={19}/>{t('Settings', 'सेटिङ')}</Link><Link to="/settings?tab=help"><CircleHelp size={19}/>{t('Help & getting started', 'सहयोग र सुरुवात')}</Link><div className="user-profile"><span className="avatar">{me.name.split(' ').map(x => x[0]).slice(0, 2).join('')}</span><div><strong>{me.name}</strong><small>{me.role}</small></div><button className="icon-button" aria-label="Sign out" onClick={async () => { await send('/auth/logout'); client.clear(); window.location.assign('/'); }}><LogOut size={17}/></button></div></div></aside>{!mobile && <nav className="tab-bar" aria-label={t('Quick navigation', 'छिटो नेभिगेसन')}>{tabs.map(([path, en, ne, Icon]) => <NavLink key={path} to={path} end={path === '/'} onMouseEnter={() => prefetchRoute(path)} onFocus={() => prefetchRoute(path)} onTouchStart={() => prefetchRoute(path)}><Icon size={21} strokeWidth={1.7}/><span>{t(en, ne)}</span></NavLink>)}<button ref={moreRef} type="button" aria-haspopup="dialog" onClick={() => setMobile(true)}><Menu size={21} strokeWidth={1.7}/><span>{t('More', 'थप')}</span></button></nav>}{mobile && <button className="mobile-backdrop" aria-label="Close menu" onClick={() => setMobile(false)}/>}<div className="main-shell"><header className="topbar"><Link to="/" className="topbar-mark mobile-only" aria-label="Hisaab home"><img src="/hisaab.svg" alt="" width="32" height="32"/></Link><form className="global-search" onSubmit={e => { e.preventDefault(); if (search.trim()) navigate(`/search?q=${encodeURIComponent(search)}`); }}><Search size={18}/><input aria-label="Search customers, products, invoices" placeholder={t('Search customers, products, invoices…', 'ग्राहक, वस्तु वा बीजक खोज्नुहोस्…')} value={search} onChange={e => setSearch(e.target.value)}/></form><div className="topbar-tools">{me.warehouses.length > 1 && !me.warehouse_id && <select className="warehouse-select" aria-label={t('Viewing warehouse', 'हेरिरहेको गोदाम')} value={warehouse} onChange={e => setWarehouse(e.target.value)}><option value="">{t('All warehouses', 'सबै गोदाम')}</option>{me.warehouses.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</select>}{me.warehouse_id && <span className="warehouse-label" title={t('The warehouse you work in', 'तपाईं काम गर्ने गोदाम')}>{me.warehouses.find(w => w.id === me.warehouse_id)?.name}</span>}<span className="fiscal-label" title={t('Fiscal year runs from 1 Shrawan to the end of Asar (mid-July to mid-July)', 'आर्थिक वर्ष साउन १ देखि असार मसान्तसम्म')}>{t('FY', 'आ.व.')} {fiscalLabel(me.calendar.fiscal_year, calendar)}</span><button className="small-button" onClick={() => setCalendar(calendar === 'ad' ? 'bs' : 'ad')} aria-label="Switch calendar">{calendar.toUpperCase()} <ChevronDown size={12}/></button><button className="small-button theme-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={theme === 'dark' ? t('Switch to light mode', 'उज्यालो मोडमा जानुहोस्') : t('Switch to dark mode', 'अँध्यारो मोडमा जानुहोस्')} title={theme === 'dark' ? t('Light mode', 'उज्यालो मोड') : t('Dark mode', 'अँध्यारो मोड')}>{theme === 'dark' ? <Sun size={17}/> : <Moon size={17}/>}</button><button className="language-button" onClick={() => setLanguage(language === 'en' ? 'ne' : 'en')}>{language === 'en' ? 'नेपाली' : 'English'}</button><Link className="avatar small" to="/settings?tab=account" aria-label={t(`My account: ${me.name}`, `मेरो खाता: ${me.name}`)} title={me.name}>{initials(me.name)}</Link></div></header>{!online && <div className="connection-banner" role="status"><WifiOff size={16}/>{t('You are offline. Drafts are preserved; reconnect to post transactions. Cached figures may be outdated.', 'इन्टरनेट छैन। मस्यौदा सुरक्षित छ; कारोबार प्रविष्ट गर्न पुनः जडान गर्नुहोस्। तथ्याङ्क पुरानो हुन सक्छ।')}</div>}<main id="main" className="main-content"><WarehouseNotice/><Suspense fallback={<PageSkeleton/>}><div className="route-view" key={location.pathname}><Routes><Route path="/" element={finance ? <Overview/> : <Navigate to={me.role === 'Warehouse' ? '/inventory' : '/sales'} replace/>}/><Route path="/sales" element={guard('/sales', <Transactions area="sales"/>)}/><Route path="/purchases" element={guard('/purchases', <Transactions area="purchases"/>)}/><Route path="/new/:kind" element={<Transactions area="editor"/>}/><Route path="/documents/:id" element={<Transactions area="detail"/>}/><Route path="/contacts/*" element={guard('/contacts', <Contacts/>)}/><Route path="/jobs" element={guard('/jobs', <JobsPage/>)}/><Route path="/inventory" element={<Inventory/>}/><Route path="/accounting" element={guard('/accounting', <Accounting/>)}/><Route path="/reports" element={guard('/reports', <Reports/>)}/><Route path="/insights" element={guard('/insights', <InsightsPage/>)}/><Route path="/settings" element={<SettingsPage/>}/><Route path="/search" element={<SearchPage/>}/><Route path="*" element={<div className="empty"><h1>Page not found</h1><Link to="/">Return to your overview</Link></div>}/></Routes></div></Suspense><footer className="app-footer"><span>Hisaab <span className="footer-divider">/</span> {t('Your business, in balance.', 'व्यवसायको स्पष्ट हिसाब।')}</span><span>{t('Nepal time', 'नेपाल समय')} (UTC+05:45)</span><Credit/></footer></main></div></div>;
}

class Boundary extends Component<{ children: ReactNode }, { error: boolean }> {
  state = { error: false };
  static getDerivedStateFromError() { return { error: true }; }
  render() { return this.state.error ? <div className="empty"><h1>This view couldn’t be loaded</h1><p>Your saved records are preserved.</p><button className="button" onClick={() => window.location.reload()}>Reload view</button></div> : this.props.children; }
}

function App() {
  const [expired, setExpired] = useState(false);
  const resetting = useLocation().pathname === '/reset-password';
  const session = useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/me'), retry: false, staleTime: Infinity });
  useEffect(() => { const onExpire = () => { if (client.getQueryData(['me'])) { setExpired(true); client.removeQueries({ predicate: query => query.queryKey[0] !== 'me' }); } }; const signedIn = () => setExpired(false); window.addEventListener('hisaab:session-expired', onExpire); window.addEventListener('hisaab:signed-in', signedIn); return () => { window.removeEventListener('hisaab:session-expired', onExpire); window.removeEventListener('hisaab:signed-in', signedIn); }; }, []);
  if (resetting) return <ResetPassword/>;
  if (expired) return <SignIn expired/>;
  if (session.isPending) return <div className="startup"><img src="/hisaab.svg" width="52" height="52" alt="Hisaab"/><p>Opening your workspace…</p></div>;
  if (session.isError) {
    if (session.error instanceof ApiError && session.error.status === 401) return <SignIn expired={expired}/>;
    return <div className="startup"><h1>Couldn’t connect to Hisaab</h1><p>Check your connection and make sure the API is running.</p><Button onClick={() => session.refetch()}>Try again</Button></div>;
  }
  return <AppProvider me={session.data}><BackupProvider><Boundary><Shell/></Boundary></BackupProvider></AppProvider>;
}

// Scrolling the page over a focused number field must not change an amount or quantity.
document.addEventListener('wheel', () => { const el = document.activeElement; if (el instanceof HTMLInputElement && el.type === 'number') el.blur(); }, { passive: true });
createRoot(document.getElementById('root')!).render(<QueryClientProvider client={client}><BrowserRouter><App/></BrowserRouter></QueryClientProvider>);
