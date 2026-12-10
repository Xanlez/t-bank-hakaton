import React, { useEffect, useRef, useState } from 'react';

export const kinds = {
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
        <strong>{statuses[job.status]}{job.campaign_year && ` · ${job.campaign_year}`}{job.progress_percent != null && ` · ${job.progress_percent}%`}</strong>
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

export default function CatalogTab({ kind, request }) {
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
  const [campaignYear, setCampaignYear] = useState(String(new Date().getFullYear()));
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

  async function update(event) {
    event.preventDefault();
    setStarting(true);
    setActionError('');
    setNotice('');
    try {
      const options = kind === 'vuz' ? { campaign_year: Number(campaignYear) } : undefined;
      const job = await request('/imports/' + kind, 'POST', options);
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
      <form className="admin-actions" onSubmit={update}>
        {kind === 'vuz' && <label className="admin-campaign-year">Год приёма
          <input type="number" min="2000" max="2100" required value={campaignYear}
            disabled={starting || pending} onChange={event => setCampaignYear(event.target.value)} />
        </label>}
        <button className="button button-primary" disabled={starting || pending}>
          {starting ? 'Запускаем…' : kinds[kind].update}
        </button>
      </form>
      <button className="button button-outline" type="button" onClick={() => { setReload(value => value + 1); historyDialog.current.showModal(); }}>
        История обновлений
      </button>
      <button className="button button-outline" type="button" onClick={() => addDialog.current.showModal()}>{kinds[kind].add}</button>
    </div>
    {latest && <p className="muted admin-status" role="status">Последнее обновление · {statuses[latest.status]}
      {latest.progress_percent != null && ` · ${latest.progress_percent}%`}
      {latest.campaign_year && ` · ${latest.campaign_year}`}</p>}
    {pending && latest.progress_percent != null && <progress className="admin-progress"
      max="100" value={latest.progress_percent} aria-label="Обработано вузов" />}
    {catalog?.campaign_year && <p className="muted admin-status">Опубликованная кампания · {catalog.campaign_year}</p>}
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
