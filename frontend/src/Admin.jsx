import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api.js';

const kinds = {
  vuz: { title: 'Вузы', update: 'Обновить вузы', add: 'Добавить вуз' },
  spo: { title: 'Колледжи', update: 'Обновить колледжи', add: 'Добавить колледж' },
};
const statuses = {
  queued: 'В очереди', running: 'Выполняется', succeeded: 'Завершён', warning: 'С предупреждениями',
  failed: 'Ошибка', interrupted: 'Прерван',
};
const dateFormat = new Intl.DateTimeFormat('ru', { dateStyle: 'short', timeStyle: 'short' });
const activeImport = job => job?.status === 'queued' || job?.status === 'running';

function ImportHistory({ dialogRef, title, jobs, loading, error }) {
  return <dialog className="auth-dialog admin-dialog" ref={dialogRef} aria-labelledby="admin-history-title">
    <button className="close-button" type="button" onClick={() => dialogRef.current.close()} aria-label="Закрыть">×</button>
    <h2 id="admin-history-title">История обновлений</h2>
    <p className="muted">{title}</p>
    {error && <p className="field-error" role="alert">{error}</p>}
    {loading && <p role="status">Загружаем историю…</p>}
    {!loading && !error && !jobs.length && <p>Обновлений пока нет.</p>}
    <ul className="admin-import-list">
      {jobs.map(job => <li key={job.id}>
        <strong>{statuses[job.status]}{job.progress_percent != null && ` · ${job.progress_percent}%`}</strong>
        <p className="muted">Запрошен {dateFormat.format(new Date(job.created_at))} · {job.requested_by}</p>
        {job.started_at && <p className="muted">Запущен {dateFormat.format(new Date(job.started_at))}</p>}
        {job.finished_at && <p className="muted">Завершён {dateFormat.format(new Date(job.finished_at))}</p>}
        {job.log && <p className="admin-log">{job.log}</p>}
      </li>)}
    </ul>
  </dialog>;
}

function AddOrganization({ dialogRef, kind, request, onAdd }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError('');
    try {
      await request('/catalog/' + kind, 'POST', { ...fields, website: fields.website.trim() || null });
      form.reset();
      dialogRef.current.close();
      onAdd();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <dialog className="auth-dialog admin-dialog" ref={dialogRef} aria-labelledby="admin-add-title"
    onClose={() => setError('')} onCancel={event => { if (busy) event.preventDefault(); }}>
    <button className="close-button" type="button" disabled={busy} onClick={() => dialogRef.current.close()} aria-label="Закрыть">×</button>
    <h2 id="admin-add-title">{kinds[kind].add}</h2>
    <form className="admin-form" onSubmit={submit}>
      <label>Название<input name="name" required maxLength={250} /></label>
      <label>Город<input name="city" required maxLength={250} /></label>
      <label>Регион<input name="region" required maxLength={250} /></label>
      <label>Сайт <span className="muted">необязательно</span><input name="website" type="url" maxLength={2083} placeholder="https://…" /></label>
      {error && <p className="field-error" role="alert">{error}</p>}
      <button className="button button-primary" disabled={busy}>{busy ? 'Сохраняем…' : 'Сохранить'}</button>
    </form>
  </dialog>;
}

function safeWebsite(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function CatalogTab({ kind, request }) {
  const addDialog = useRef(null);
  const historyDialog = useRef(null);
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState('');
  const [jobs, setJobs] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState('');
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState('');
  const [actionError, setActionError] = useState('');
  const latest = jobs[0];
  const pending = activeImport(latest);
  const finishedAt = latest?.finished_at;

  useEffect(() => {
    let current = true;
    setCatalog(null);
    setCatalogError('');
    const params = new URLSearchParams({ ...filters, page });
    request('/catalog/' + kind + '?' + params).then(data => {
      if (current) setCatalog(data);
    }).catch(error => {
      if (current) setCatalogError(error.message);
    });
    return () => { current = false; };
  }, [kind, request, filters, page, reload, finishedAt]);

  useEffect(() => {
    let current = true;
    let timer;
    let controller;

    async function refreshHistory() {
      controller = new AbortController();
      const deadline = setTimeout(() => controller.abort(), 8000);
      let delay = 7000;
      try {
        const { jobs: history } = await request('/imports/' + kind, 'GET', undefined, { signal: controller.signal });
        if (!current) return;
        setJobs(history);
        setHistoryError('');
        delay = history.some(activeImport) ? 3000 : 7000;
      } catch (error) {
        if (!current) return;
        setHistoryError(error.message);
        if ([401, 403].includes(error.status)) return;
      } finally {
        clearTimeout(deadline);
        if (current) setHistoryLoading(false);
      }
      if (current) timer = setTimeout(refreshHistory, delay);
    }

    refreshHistory();
    return () => {
      current = false;
      clearTimeout(timer);
      controller?.abort();
    };
  }, [kind, request, starting, reload]);

  async function update() {
    setStarting(true);
    setActionError('');
    setNotice('');
    try {
      const job = await request('/imports/' + kind, 'POST');
      setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)]);
    } catch (error) {
      setActionError(error.message);
    } finally {
      setStarting(false);
    }
  }

  function search(event) {
    event.preventDefault();
    setFilters(Object.fromEntries([...new FormData(event.currentTarget)].filter(([, value]) => value.trim())));
    setPage(1);
  }

  return <section className="admin-card" aria-label={kinds[kind].title}>
    <div className="admin-actions">
      <button className="button button-primary" type="button" onClick={update} disabled={starting || pending}>
        {starting ? 'Запускаем…' : kinds[kind].update}
      </button>
      <button className="button button-outline" type="button" onClick={() => { setReload(value => value + 1); historyDialog.current.showModal(); }}>
        История обновлений
      </button>
      <button className="button button-outline" type="button" onClick={() => addDialog.current.showModal()}>{kinds[kind].add}</button>
    </div>
    {latest && <p className="muted admin-status" role="status">Последнее обновление · {statuses[latest.status]}
      {latest.progress_percent != null && ` · ${latest.progress_percent}%`}</p>}
    {pending && latest.progress_percent != null && <progress className="admin-progress"
      max="100" value={latest.progress_percent} aria-label="Обработано вузов" />}
    {notice && <p className="admin-status" role="status">{notice}</p>}
    {actionError && <p className="field-error" role="alert">{actionError}</p>}
    <form className="admin-filters" onSubmit={search}>
      <label>Название<input name="q" maxLength={250} type="search" /></label>
      <label>Город<input name="city" maxLength={250} /></label>
      <label>Регион<input name="region" maxLength={250} /></label>
      <label>Источник<select name="source"><option value="">Все</option><option value="gosuslugi">Госуслуги</option><option value="manual">Добавлено вручную</option></select></label>
      <div className="admin-actions">
        <button className="button button-outline">Найти</button>
        <button className="text-button" type="reset" onClick={() => { setFilters({}); setPage(1); }}>Сбросить</button>
      </div>
    </form>
    {catalogError ? <p className="field-error" role="alert">{catalogError}</p>
      : !catalog ? <p role="status">Загружаем каталог…</p>
      : !catalog.items.length ? <p>Организаций по этим параметрам нет.</p>
      : <ul className="admin-organizations">
        {catalog.items.map(item => {
          const website = safeWebsite(item.website);
          return <li key={item.id}>
            <div><strong>{item.name || 'Название не указано'}</strong>
              <p className="muted">{[item.city, item.region].filter(Boolean).join(' · ')}</p>
              {website && <a className="admin-website" href={website} target="_blank" rel="noreferrer">Сайт организации</a>}
            </div>
            <span className="admin-source">{item.source === 'manual' ? 'Добавлено вручную' : 'Госуслуги'}</span>
          </li>;
        })}
      </ul>}
    {(page > 1 || catalog?.has_next) && <nav className="admin-actions admin-pagination" aria-label="Страницы каталога">
      <button className="button button-outline" disabled={page === 1} onClick={() => setPage(page - 1)}>Назад</button>
      <span>Страница {page}</span>
      <button className="button button-outline" disabled={!catalog?.has_next || page >= 10000} onClick={() => setPage(page + 1)}>Дальше</button>
    </nav>}
    <AddOrganization dialogRef={addDialog} kind={kind} request={request} onAdd={() => {
      setNotice('Организация добавлена.');
      setPage(1);
      setReload(value => value + 1);
    }} />
    <ImportHistory dialogRef={historyDialog} title={kinds[kind].title} jobs={jobs} loading={historyLoading} error={historyError} />
  </section>;
}

function AdminUsers({ request, email, onDenied }) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [changing, setChanging] = useState(null);

  useEffect(() => {
    let current = true;
    setError('');
    setData(null);
    const params = new URLSearchParams({ q: query, page });
    request('/users?' + params).then(result => {
      if (current) setData(result);
    }).catch(failure => {
      if (current) setError(failure.message);
    });
    return () => { current = false; };
  }, [request, query, page]);

  async function changeRole(user) {
    const role = user.role === 'admin' ? 'user' : 'admin';
    setChanging(user.email);
    setError('');
    try {
      const updated = await request('/users/role', 'PUT', { email: user.email, role });
      setData(current => current && { ...current, items: current.items.map(item => item.email === updated.email ? updated : item) });
      if (updated.email === email && updated.role === 'user') onDenied(403);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setChanging(null);
    }
  }

  return <section className="admin-card">
    <form className="admin-filters" onSubmit={event => {
      event.preventDefault();
      setPage(1);
      setQuery(new FormData(event.currentTarget).get('email').trim());
    }}>
      <label>Почта<input name="email" type="search" maxLength={254} disabled={changing !== null} /></label>
      <div className="admin-actions"><button className="button button-outline" disabled={changing !== null}>Найти</button></div>
    </form>
    {error && <p className="field-error" role="alert">{error}</p>}
    {!data && !error && <p role="status">Загружаем пользователей…</p>}
    {data && !data.items.length && <p>Пользователи не найдены.</p>}
    {data && <ul className="admin-organizations">
      {data.items.map(user => <li key={user.email}>
        <div>
          <strong>{user.email}</strong>
          <p className="muted">{user.role === 'admin' ? 'Администратор' : 'Пользователь'}{user.email === email && ' · Вы'}</p>
        </div>
        <button className="button button-outline" type="button" disabled={changing !== null} onClick={() => changeRole(user)}>
          {changing === user.email ? 'Сохраняем…' : user.role === 'admin' ? 'Снять права' : 'Назначить администратором'}
        </button>
      </li>)}
    </ul>}
    {(page > 1 || data?.has_next) && <nav className="admin-actions admin-pagination" aria-label="Страницы пользователей">
      <button className="button button-outline" disabled={page === 1 || changing !== null} onClick={() => setPage(page - 1)}>Назад</button>
      <span>Страница {page}</span>
      <button className="button button-outline" disabled={!data?.has_next || page >= 10000 || changing !== null} onClick={() => setPage(page + 1)}>Дальше</button>
    </nav>}
  </section>;
}

export default function Admin({ path, account, onDenied }) {
  const [kind, setKind] = useState('vuz');
  const request = useCallback(async (endpoint, method, data, options) => {
    try {
      return await api('/admin' + endpoint, method, data, options);
    } catch (error) {
      if ([401, 403].includes(error.status)) onDenied(error.status);
      throw error;
    }
  }, [onDenied]);

  return <main className="shell admin-page">
    <div className="admin-top">
      {path === '/admin' ? <h1>Админка</h1> : <a className="back-link" href="/#/admin">Админка</a>}
    </div>
    {path === '/admin/catalog' ? <>
      <h1>База колледжей и вузов</h1>
      <div className="admin-tabs" role="group" aria-label="Тип организаций">
        {Object.entries(kinds).map(([id, item]) => <button key={id} type="button" className="button button-outline"
          aria-pressed={kind === id} onClick={() => setKind(id)}>{item.title}</button>)}
      </div>
      <CatalogTab key={kind} kind={kind} request={request} />
    </> : path === '/admin/users' ? <>
      <h1>Пользователи</h1>
      <AdminUsers request={request} email={account.email} onDenied={onDenied} />
    </> : path === '/admin/metrics' ? <h1>Метрики</h1> : <nav className="admin-links" aria-label="Разделы админки">
      <a className="admin-card" href="/#/admin/catalog">База колледжей и вузов</a>
      <a className="admin-card" href="/#/admin/users">Пользователи</a>
      <a className="admin-card" href="/#/admin/metrics">Метрики</a>
    </nav>}
  </main>;
}
