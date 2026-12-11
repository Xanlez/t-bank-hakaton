import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';

export const numberFormat = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });

export function money(value) {
  return value == null ? null : `${numberFormat.format(value)} ₽`;
}

export function plural(count, one, few, many) {
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

export function useDebounced(value, delay = 350) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export function Chip({ children, tone = 'neutral' }) {
  return <span className={`catalog-chip catalog-chip-${tone}`}>{children}</span>;
}

export function Badge({ children, tone }) {
  return <span className={`catalog-badge${tone ? ` catalog-badge-${tone}` : ''}`}>{children}</span>;
}

export function Skeletons({ count = 6 }) {
  return <div className="catalog-grid" aria-hidden="true">
    {Array.from({ length: count }, (_, index) => <div className="catalog-card catalog-skeleton" key={index}>
      <div className="skeleton-line skeleton-line-lg" />
      <div className="skeleton-line" />
      <div className="skeleton-line skeleton-line-sm" />
      <div className="skeleton-row"><div className="skeleton-pill" /><div className="skeleton-pill" /></div>
    </div>)}
  </div>;
}

export function ErrorState({ message, onRetry, title = 'Не получилось загрузить данные' }) {
  return <div className="catalog-state" role="alert">
    <p className="catalog-state-title">{title}</p>
    <p className="muted">{message}</p>
    {onRetry && <button className="button button-outline" type="button" onClick={onRetry}>Попробовать снова</button>}
  </div>;
}

export function EmptyState({ title, hint }) {
  return <div className="catalog-state">
    <p className="catalog-state-title">{title}</p>
    {hint && <p className="muted">{hint}</p>}
  </div>;
}

export function SpecialtyPicker({ value, options, onChange, placeholder = 'Любая' }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const selected = options.find(item => item.code === value);
  const matches = useMemo(() => {
    const needle = text.trim().toLowerCase();
    const base = needle
      ? options.filter(item => `${item.code} ${item.name}`.toLowerCase().includes(needle))
      : options;
    return base.slice(0, 60);
  }, [options, text]);

  function pick(item) {
    onChange(item ? item.code : '');
    setText('');
    setOpen(false);
  }

  return <div className={`specialty-picker${open ? ' is-open' : ''}`}>
    <input
      type="text"
      role="combobox"
      aria-expanded={open}
      aria-autocomplete="list"
      value={open ? text : selected ? `${selected.code} — ${selected.name}` : ''}
      placeholder={open ? 'Начните вводить название' : placeholder}
      onFocus={() => { setText(''); setOpen(true); }}
      onChange={event => { setText(event.target.value); setOpen(true); }}
      onBlur={() => setTimeout(() => setOpen(false), 140)}
      onKeyDown={event => {
        if (event.key === 'Enter') { event.preventDefault(); if (matches[0]) pick(matches[0]); }
        if (event.key === 'Escape') setOpen(false);
      }}
    />
    {selected && <button type="button" className="specialty-clear" aria-label="Сбросить специальность"
      onClick={() => pick(null)}>×</button>}
    {open && <ul className="specialty-list" role="listbox">
      {matches.length === 0 && <li className="specialty-empty">Ничего не найдено</li>}
      {matches.map(item => <li key={item.code} role="option" aria-selected={item.code === value}
        onMouseDown={event => { event.preventDefault(); pick(item); }}>
        <span className="specialty-code">{item.code}</span>
        <span>{item.name}</span>
        <span className="specialty-count">{item.count}</span>
      </li>)}
    </ul>}
  </div>;
}

const CATALOG_TABS = [
  { kind: 'vuz', href: '/vuz', label: 'Вузы' },
  { kind: 'spo', href: '/spo', label: 'Колледжи и техникумы' },
];

export function CatalogTabs({ active, onSelect }) {
  const navRef = useRef(null);
  const [indicator, setIndicator] = useState({ left: 4, width: 0 });

  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return undefined;
    function measure() {
      const current = nav.querySelector(`a[data-kind="${active}"]`);
      if (!current) return;
      const navRect = nav.getBoundingClientRect();
      const rect = current.getBoundingClientRect();
      setIndicator({ left: rect.left - navRect.left, width: rect.width });
    }
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(nav);
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [active]);

  return <nav className="catalog-tabs" aria-label="Тип организаций" ref={navRef}>
    <span
      className="catalog-tabs-indicator"
      aria-hidden="true"
      style={{ left: `${indicator.left}px`, width: `${indicator.width}px` }}
    />
    {CATALOG_TABS.map(tab => <a
      key={tab.kind}
      href={tab.href}
      data-kind={tab.kind}
      aria-current={active === tab.kind ? 'page' : undefined}
      onClick={event => {
        if (!onSelect || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
        event.preventDefault();
        onSelect(tab.kind);
      }}
    >
      <span className="catalog-tab-icon" aria-hidden="true" />{tab.label}
    </a>)}
  </nav>;
}

const IMPORT_LABELS = {
  queued: 'в очереди',
  running: 'выполняется',
  succeeded: 'завершено',
  warning: 'с предупреждениями',
  failed: 'ошибка',
  interrupted: 'прервано',
};

const REFRESH_TITLES = { vuz: 'Обновить вузы', spo: 'Обновить СПО' };
const ADD_TITLES = { vuz: 'Добавить вуз', spo: 'Добавить колледж' };
const KINDS = { vuz: 'вуз', spo: 'колледж' };

const isActive = job => job?.status === 'queued' || job?.status === 'running';

export function AdminPanel({ kind, account, onChanged }) {
  const isAdmin = account?.role === 'admin';
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [jobs, setJobs] = useState([]);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');
  const [addOpen, setAddOpen] = useState(false);
  const changedCallback = useRef(onChanged);
  const wasActive = useRef(false);
  changedCallback.current = onChanged;

  useEffect(() => {
    if (!isAdmin) return undefined;
    let current = true;
    let timer;

    async function refresh() {
      try {
        const { jobs: history } = await api(`/admin/imports/${kind}`);
        if (!current) return;
        setJobs(history);
        setError('');
        const active = isActive(history[0]);
        if (wasActive.current && !active) changedCallback.current?.();
        wasActive.current = active;
        if (active) timer = setTimeout(refresh, 3000);
      } catch (failure) {
        if (current) setError(failure.message);
      }
    }

    wasActive.current = false;
    refresh();
    return () => { current = false; clearTimeout(timer); };
  }, [isAdmin, kind, starting]);

  if (!isAdmin) return null;

  const latest = jobs[0];
  const pending = starting || isActive(latest);
  const statusKey = latest?.status;

  async function refreshCatalog(event) {
    event.preventDefault();
    setStarting(true);
    setError('');
    try {
      const job = await api(
        `/admin/imports/${kind}`,
        'POST',
        kind === 'vuz' ? { campaign_year: Number(year) } : undefined,
      );
      setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)]);
      wasActive.current = true;
    } catch (failure) {
      setError(failure.message);
    } finally {
      setStarting(false);
    }
  }

  return <>
    <aside className={`admin-panel${pending ? ' is-busy' : ''}`} aria-label="Админ-панель">
      <div className="admin-panel-head">
        <span className="admin-panel-badge">Админ</span>
        {latest && <span className={`admin-panel-state admin-panel-state-${statusKey}`}>
          {IMPORT_LABELS[statusKey] || statusKey}
        </span>}
      </div>
      <form className="admin-panel-form" onSubmit={refreshCatalog}>
        {kind === 'vuz' && <label className="admin-panel-year">Год
          <input type="number" min="2000" max="2100" required value={year}
            disabled={pending} onChange={event => setYear(event.target.value)} />
        </label>}
        <button className="button button-primary admin-panel-update" disabled={pending}>
          {starting ? 'Запускаем…' : REFRESH_TITLES[kind]}
        </button>
      </form>
      <button className="admin-panel-add" type="button" onClick={() => setAddOpen(true)}>
        + {ADD_TITLES[kind]}
      </button>
      {latest && <p className="admin-panel-meta">
        {latest.campaign_year ? `${latest.campaign_year}` : 'без года'}
        {latest.progress_percent != null && ` · ${latest.progress_percent}%`}
      </p>}
      {pending && latest?.progress_percent != null && <progress
        className="admin-progress" max="100" value={latest.progress_percent}
        aria-label="Прогресс обновления" />}
      {latest?.status === 'failed' && latest.log && <p className="field-error">{latest.log}</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
    </aside>
    <AddOrganizationDialog
      open={addOpen}
      kind={kind}
      onClose={() => setAddOpen(false)}
      onAdded={name => { setAddOpen(false); changedCallback.current?.(name); }}
    />
  </>;
}

function AddOrganizationDialog({ open, kind, onClose, onAdded }) {
  const dialog = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) {
      node.showModal();
    } else if (!open && node.open) {
      node.close();
    }
  }, [open]);

  async function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError('');
    try {
      await api('/admin/catalog/' + kind, 'POST', {
        name: fields.name.trim(),
        city: fields.city.trim(),
        region: fields.region.trim(),
        website: fields.website.trim() || null,
      });
      form.reset();
      onAdded(fields.name.trim());
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <dialog className="auth-dialog admin-dialog" ref={dialog} aria-labelledby="add-org-title"
    onClose={onClose} onCancel={event => { if (busy) event.preventDefault(); }}>
    <button className="close-button" type="button" disabled={busy}
      onClick={() => dialog.current.close()} aria-label="Закрыть">×</button>
    <h2 id="add-org-title">{ADD_TITLES[kind]}</h2>
    <p className="muted">Организация появится в каталоге и будет помечена как добавленная вручную.</p>
    <form className="admin-form" onSubmit={submit}>
      <label>Название<input name="name" required maxLength={250} /></label>
      <label>Город<input name="city" required maxLength={250} /></label>
      <label>Регион<input name="region" required maxLength={250} /></label>
      <label>Сайт <span className="muted">необязательно</span>
        <input name="website" type="url" maxLength={2083} placeholder="https://…" />
      </label>
      {error && <p className="field-error" role="alert">{error}</p>}
      <button className="button button-primary" disabled={busy}>
        {busy ? 'Сохраняем…' : 'Сохранить'}
      </button>
    </form>
  </dialog>;
}