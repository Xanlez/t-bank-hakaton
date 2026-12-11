import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api.js';
import {
  Badge,
  Chip,
  EmptyState,
  ErrorState,
  numberFormat,
  plural,
} from './catalog/common.jsx';

const SCORE_MAX = 100;
const DEFAULT_ROWS = [{ id: 1, score: '' }];
const UNIVERSITIES_STEP = 12;

function readInitialQuery() {
  const params = new URLSearchParams(location.search);
  const raw = params.get('subjects');
  if (!raw) return null;
  const seen = new Set();
  const rows = [];
  for (const chunk of raw.split(',')) {
    const [idPart, scorePart] = chunk.split(':');
    const id = Number(idPart);
    const score = Number(scorePart);
    if (!Number.isInteger(id) || id <= 0 || !Number.isInteger(score) || score < 0 || score > SCORE_MAX) continue;
    if (seen.has(id)) continue;
    seen.add(id);
    rows.push({ id, score: String(score) });
  }
  if (!rows.length) return null;
  return {
    rows,
    points: params.get('points') === 'passing' ? 'passing' : 'min',
  };
}

function scoreHint(value) {
  if (value === '') return '';
  const score = Number(value);
  if (!Number.isInteger(score) || score < 0 || score > SCORE_MAX) return 'Балл должен быть от 0 до 100.';
  return '';
}

export function EgeSelection() {
  const initial = useMemo(readInitialQuery, []);
  const [meta, setMeta] = useState(null);
  const [metaLoading, setMetaLoading] = useState(true);
  const [metaError, setMetaError] = useState('');
  const [metaAttempt, setMetaAttempt] = useState(0);
  const [rows, setRows] = useState(initial?.rows ?? DEFAULT_ROWS);
  const [pointsType, setPointsType] = useState(initial?.points ?? 'min');
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [level, setLevel] = useState('');
  const [sort, setSort] = useState('default');
  const [visible, setVisible] = useState(24);
  const [expanded, setExpanded] = useState(() => new Set());
  const [details, setDetails] = useState({});
  const [uniVisible, setUniVisible] = useState({});
  const [addOpen, setAddOpen] = useState(false);
  const [addQuery, setAddQuery] = useState('');
  const [helpOpen, setHelpOpen] = useState(false);
  const autoSubmitted = useRef(false);
  const resultsRef = useRef(null);
  const formRef = useRef(null);
  const addDialog = useRef(null);
  const helpDialog = useRef(null);

  useEffect(() => {
    document.title = 'Подбор по баллам ЕГЭ — Т-Будущее';
  }, []);

  useEffect(() => {
    let active = true;
    setMetaLoading(true);
    setMetaError('');
    api('/ege/meta')
      .then(data => { if (active) setMeta(data); })
      .catch(failure => { if (active) setMetaError(failure.message); })
      .finally(() => { if (active) setMetaLoading(false); });
    return () => { active = false; };
  }, [metaAttempt]);

  const subjectById = useMemo(
    () => new Map((meta?.subjects ?? []).map(subject => [subject.id, subject])),
    [meta],
  );

  useEffect(() => {
    if (!meta) return;
    const known = new Set(meta.subjects.map(subject => subject.id));
    setRows(current => {
      const next = current.filter(row => known.has(row.id));
      return next.length ? next : [{ id: meta.subjects[0]?.id ?? 1, score: '' }];
    });
  }, [meta]);

  async function runSelection(nextRows, nextPoints) {
    const subjects = [];
    for (const row of nextRows) {
      if (row.score === '') continue;
      const score = Number(row.score);
      if (!Number.isInteger(score) || score < 0 || score > SCORE_MAX) {
        setError(`Баллы по каждому предмету должны быть целыми числами от 0 до ${SCORE_MAX}.`);
        return;
      }
      subjects.push({ id: row.id, score });
    }
    if (!subjects.length) {
      setError('Укажи баллы хотя бы по одному предмету.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const data = await api('/ege/specialties', 'POST', {
        subjects,
        points_type: nextPoints,
      });
      setResult({ ...data, request: { subjects, points_type: nextPoints } });
      setExpanded(new Set());
      setDetails({});
      setUniVisible({});
      setQuery('');
      setLevel('');
      setSort('default');
      setVisible(24);
      const params = new URLSearchParams();
      params.set('subjects', subjects.map(item => `${item.id}:${item.score}`).join(','));
      if (nextPoints === 'passing') params.set('points', 'passing');
      history.replaceState(null, '', `/vuz/ege?${params.toString()}`);
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    if (!meta || !initial || autoSubmitted.current) return;
    autoSubmitted.current = true;
    const known = new Set(meta.subjects.map(subject => subject.id));
    const subjects = initial.rows.filter(row => known.has(row.id));
    if (!subjects.length) return;
    setRows(subjects);
    setPointsType(initial.points);
    runSelection(subjects, initial.points);
  }, [meta]);

  useEffect(() => {
    const node = addDialog.current;
    if (!node) return;
    if (addOpen && !node.open) node.showModal();
    else if (!addOpen && node.open) node.close();
  }, [addOpen]);

  useEffect(() => {
    const node = helpDialog.current;
    if (!node) return;
    if (helpOpen && !node.open) node.showModal();
    else if (!helpOpen && node.open) node.close();
  }, [helpOpen]);

  useEffect(() => {
    setVisible(24);
  }, [query, level, sort]);

  const availableSubjects = useMemo(() => {
    const used = new Set(rows.map(row => row.id));
    const needle = addQuery.trim().toLowerCase();
    return (meta?.subjects ?? []).filter(subject => (
      !used.has(subject.id) && (!needle || subject.name.toLowerCase().includes(needle))
    ));
  }, [meta, rows, addQuery]);

  const items = result?.items ?? [];
  const levels = useMemo(
    () => [...new Set(items.map(item => item.level).filter(Boolean))],
    [items],
  );
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    let next = items.filter(item => {
      if (level && item.level !== level) return false;
      if (!needle) return true;
      return `${item.code} ${item.name}`.toLowerCase().includes(needle);
    });
    if (sort === 'name') next = [...next].sort((a, b) => a.name.localeCompare(b.name, 'ru'));
    if (sort === 'code') next = [...next].sort((a, b) => a.code.localeCompare(b.code, 'ru'));
    return next;
  }, [items, query, level, sort]);
  const visibleItems = filtered.slice(0, visible);

  function updateScore(id, value) {
    const digits = value.replace(/\D/g, '').slice(0, 3);
    const normalized = digits === '' ? '' : String(Math.min(SCORE_MAX, Number(digits)));
    setRows(current => current.map(row => (row.id === id ? { ...row, score: normalized } : row)));
  }

  function addSubject(id) {
    setRows(current => (
      current.some(row => row.id === id) ? current : [...current, { id, score: '' }]
    ));
    setAddOpen(false);
    setAddQuery('');
  }

  function removeSubject(id) {
    setRows(current => current.filter(row => row.id !== id));
  }

  async function loadSpecialty(item, force = false) {
    const current = details[item.id];
    if (!force && (current?.loading || current?.data)) return;
    const request = result?.request;
    if (!request) return;
    if (!item.level_id) {
      setDetails(previous => ({
        ...previous,
        [item.id]: { loading: false, data: null, error: 'Не удалось определить уровень образования для этой специальности.' },
      }));
      return;
    }
    setDetails(previous => ({
      ...previous,
      [item.id]: { loading: true, data: null, error: '' },
    }));
    try {
      const data = await api('/ege/specialty', 'POST', {
        subjects: request.subjects,
        points_type: request.points_type,
        okso_code: item.code,
        education_level: item.level_id,
      });
      setDetails(previous => ({
        ...previous,
        [item.id]: { loading: false, data, error: '' },
      }));
    } catch (failure) {
      setDetails(previous => ({
        ...previous,
        [item.id]: { loading: false, data: null, error: failure.message },
      }));
    }
  }

  function toggleSpecialty(item) {
    const key = item.id;
    if (expanded.has(key)) {
      setExpanded(current => {
        const next = new Set(current);
        next.delete(key);
        return next;
      });
      return;
    }
    setExpanded(current => new Set(current).add(key));
    if (!details[key]) loadSpecialty(item);
  }

  function showMoreUniversities(id) {
    setUniVisible(current => ({ ...current, [id]: (current[id] ?? UNIVERSITIES_STEP) + UNIVERSITIES_STEP }));
  }

  const activeFilters = Boolean(query || level || sort !== 'default');

  return <main className="shell catalog-page ege-page">
    <a className="back-link" href="/vuz">← Все вузы</a>

    <section className="catalog-head ege-head" aria-labelledby="ege-title">
      <div className="catalog-head-text">
        <p className="catalog-eyebrow">Навигатор вузов</p>
        <h1 id="ege-title">Подбор специальностей по баллам ЕГЭ</h1>
        <p className="catalog-lede">
          Укажи предметы и баллы — покажем специальности, на которые с ними можно поступить.
          Подбор выполняет сервис Госуслуг, поэтому данные всегда актуальны.
        </p>
      </div>
    </section>

    {metaLoading
      ? <div className="ege-loading" role="status">Загружаем список предметов ЕГЭ…</div>
      : metaError
        ? <ErrorState
            title="Не получилось загрузить предметы ЕГЭ"
            message={metaError}
            onRetry={() => setMetaAttempt(value => value + 1)}
          />
        : <>
          <form className="ege-form" ref={formRef} onSubmit={event => { event.preventDefault(); runSelection(rows, pointsType); }}>
            <div className="ege-form-head">
              <h2>Твои результаты</h2>
              <p className="muted">Предметы можно добавлять и убирать — выбери те, которые сдаёшь.</p>
            </div>

            <div className="ege-points">
              <span className="ege-points-label">Вид баллов</span>
              <label>
                <input
                  type="radio" name="points-type" value="min"
                  checked={pointsType === 'min'}
                  onChange={() => setPointsType('min')}
                />
                Минимальный
              </label>
              <label>
                <input
                  type="radio" name="points-type" value="passing"
                  checked={pointsType === 'passing'}
                  onChange={() => setPointsType('passing')}
                />
                Проходной
              </label>
              <button type="button" className="text-button" onClick={() => setHelpOpen(true)}>
                В чём разница
              </button>
            </div>

            <div className="ege-rows">
              {rows.map(row => {
                const subject = subjectById.get(row.id);
                const name = subject?.name || `Предмет ${row.id}`;
                return <div className="ege-row" key={row.id}>
                  <span className="ege-subject-name">{name}</span>
                  <label className="ege-score">
                    <span>Баллы</span>
                    <input
                      type="text" inputMode="numeric" autoComplete="off"
                      value={row.score}
                      onChange={event => updateScore(row.id, event.target.value)}
                      placeholder="0"
                      aria-label={`Баллы по предмету «${name}»`}
                    />
                    <span className="ege-score-max">из {SCORE_MAX}</span>
                  </label>
                  <button
                    type="button" className="ege-remove"
                    onClick={() => removeSubject(row.id)}
                    aria-label={`Убрать предмет «${name}»`}
                    disabled={rows.length === 1}
                  >×</button>
                  {scoreHint(row.score) && <span className="ege-score-error">{scoreHint(row.score)}</span>}
                </div>;
              })}
            </div>

            <div className="ege-actions">
              <button
                type="button" className="button button-outline"
                onClick={() => setAddOpen(true)}
                disabled={rows.length >= (meta?.subjects?.length ?? 0)}
              >
                + Добавить предмет
              </button>
              <button type="submit" className="button button-primary" disabled={submitting}>
                {submitting ? 'Подбираем…' : 'Подобрать'}
              </button>
            </div>

            {error && <p className="field-error" role="alert">{error}</p>}
            <p className="ege-form-note">
              Данные подбора — с портала Госуслуг. Одинаковые запросы кэшируются, чтобы не нагружать источник.
            </p>
          </form>

          {result && <section className="ege-results" ref={resultsRef} aria-labelledby="ege-results-title">
            <div className="ege-results-head">
              <div>
                <h2 id="ege-results-title">
                  Подобрано {numberFormat.format(result.total)} {plural(result.total, 'специальность', 'специальности', 'специальностей')}
                </h2>
                <p className="muted">
                  {result.points_type === 'passing'
                    ? 'По проходным баллам прошлого года'
                    : 'По минимальным баллам вузов'}
                  {' · '}данные Госуслуг
                  {result.stale && ' · источник временно недоступен, показан сохранённый результат'}
                </p>
              </div>
              <button
                type="button" className="text-button"
                onClick={() => formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
              >
                Изменить предметы и баллы
              </button>
            </div>

            {result.total === 0
              ? <EmptyState
                  title="С такими баллами ничего не нашлось"
                  hint="Попробуй добавить ещё предмет или выбрать минимальные баллы."
                />
              : <>
                <div className="ege-filters">
                  <div className="catalog-search catalog-search-sm">
                    <span className="catalog-search-icon" aria-hidden="true" />
                    <input
                      type="search" value={query} onChange={event => setQuery(event.target.value)}
                      placeholder="Специальность или код" aria-label="Поиск по специальностям"
                    />
                  </div>
                  <label className="catalog-select">
                    <span>Уровень</span>
                    <select value={level} onChange={event => setLevel(event.target.value)}>
                      <option value="">Любой</option>
                      {levels.map(name => <option key={name} value={name}>{name}</option>)}
                    </select>
                  </label>
                  <label className="catalog-select">
                    <span>Сортировка</span>
                    <select value={sort} onChange={event => setSort(event.target.value)}>
                      <option value="default">По популярности</option>
                      <option value="name">По названию</option>
                      <option value="code">По коду</option>
                    </select>
                  </label>
                  {activeFilters && <button type="button" className="text-button" onClick={() => {
                    setQuery(''); setLevel(''); setSort('default');
                  }}>Сбросить</button>}
                </div>

                <p className="catalog-active" aria-live="polite">
                  {activeFilters
                    ? `Показано ${numberFormat.format(filtered.length)} из ${numberFormat.format(result.total)}`
                    : 'Специальности отсортированы по популярности'}
                </p>

                {filtered.length === 0
                  ? <EmptyState
                      title="Ничего не нашлось"
                      hint="Попробуй изменить запрос или сбросить фильтры."
                    />
                  : <div className="ege-result-list">
                    {visibleItems.map(item => {
                      const isOpen = expanded.has(item.id);
                      const detail = details[item.id];
                      return <article className="ege-result" key={item.id}>
                        <div className="ege-result-head">
                          <div className="ege-result-title">
                            <span className="spec-code">{item.code}</span>
                            <h3>{item.name}</h3>
                          </div>
                          <div className="ege-result-badges">
                            {item.level && <Chip>{item.level}</Chip>}
                            {item.educational_loan && <Chip>образовательный кредит</Chip>}
                          </div>
                        </div>
                        <button
                          type="button" className="ege-result-toggle"
                          aria-expanded={isOpen}
                          onClick={() => toggleSpecialty(item)}
                        >
                          {isOpen ? 'Скрыть вузы' : 'Показать вузы, где есть шанс поступить'}
                          <span className={`spec-chevron${isOpen ? ' is-open' : ''}`} aria-hidden="true" />
                        </button>

                        {isOpen && <div className="ege-universities">
                          {detail?.loading && <div className="ege-loading" role="status">Загружаем вузы…</div>}
                          {detail?.error && <ErrorState message={detail.error} onRetry={() => loadSpecialty(item, true)} />}
                          {detail?.data && <>
                            {detail.data.entrance_subjects?.length > 0 && <p className="ege-entrance">
                              <strong>Возможные ЕГЭ:</strong>{' '}
                              {detail.data.entrance_subjects.map(subject => subject.name).join(', ')}
                            </p>}
                            <p className="muted ege-uni-count">
                              {detail.data.total > 0
                                ? `Найдено ${numberFormat.format(detail.data.total)} ${plural(detail.data.total, 'вуз', 'вуза', 'вузов')}`
                                : 'С такими баллами вузов по этой специальности не нашлось.'}
                              {detail.data.stale && ' · показан сохранённый результат'}
                            </p>
                            {detail.data.total > 0 && <div className="ege-uni-grid">
                              {detail.data.universities
                                .slice(0, uniVisible[item.id] ?? UNIVERSITIES_STEP)
                                .map(university => <UniversityCard key={university.id} university={university} />)}
                            </div>}
                            {detail.data.total > (uniVisible[item.id] ?? UNIVERSITIES_STEP) && <button
                              type="button" className="button button-outline ege-more"
                              onClick={() => showMoreUniversities(item.id)}
                            >
                              Показать ещё
                            </button>}
                          </>}
                        </div>}
                      </article>;
                    })}
                  </div>}

                {visible < filtered.length && <button
                  type="button" className="button button-outline ege-more"
                  onClick={() => setVisible(value => value + 24)}
                >
                  Показать ещё {numberFormat.format(Math.min(24, filtered.length - visible))}
                </button>}
              </>}
          </section>}
        </>}

    <dialog
      className="auth-dialog ege-dialog" ref={addDialog}
      aria-labelledby="ege-add-title"
      onClose={() => setAddOpen(false)}
    >
      <button className="close-button" type="button" onClick={() => setAddOpen(false)} aria-label="Закрыть">×</button>
      <h2 id="ege-add-title">Добавить предмет</h2>
      <p className="muted">Выбери предмет, по которому сдаёшь ЕГЭ.</p>
      <input
        type="search" className="ege-subject-search"
        value={addQuery} onChange={event => setAddQuery(event.target.value)}
        placeholder="Найти предмет" aria-label="Найти предмет"
      />
      <div className="ege-subject-list">
        {availableSubjects.length === 0
          ? <p className="muted">Все предметы уже добавлены.</p>
          : availableSubjects.map(subject => <button
              key={subject.id} type="button"
              onClick={() => addSubject(subject.id)}
            >
              {subject.name}
            </button>)}
      </div>
    </dialog>

    <dialog
      className="auth-dialog ege-dialog" ref={helpDialog}
      aria-labelledby="ege-help-title"
      onClose={() => setHelpOpen(false)}
    >
      <button className="close-button" type="button" onClick={() => setHelpOpen(false)} aria-label="Закрыть">×</button>
      <h2 id="ege-help-title">Минимальный и проходной балл</h2>
      <div className="ege-help">
        <p><strong>Минимальный</strong> — порог, который устанавливает вуз. Если балл ниже, документы не примут.</p>
        <p><strong>Проходной</strong> — балл, с которым зачисляли в прошлом году. Он зависит от конкурса и меняется каждый год.</p>
        <p>Подбор показывает специальности, где твои баллы проходят по выбранному критерию. Это ориентир, а не гарантия поступления.</p>
      </div>
    </dialog>
  </main>;
}

function UniversityCard({ university }) {
  const external = !university.local;
  const href = external
    ? `https://www.gosuslugi.ru/vuznavigator/universities/${university.id}`
    : `/vuz/${university.id}`;
  const place = [university.city, university.region !== university.city ? university.region : '']
    .filter(Boolean)
    .join(', ');
  return <a
    className="ege-uni-card" href={href}
    {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
  >
    <div className="ege-uni-head">
      <h4>{university.name}</h4>
      {external && <span className="ege-uni-arrow" aria-hidden="true">↗</span>}
    </div>
    {place && <p className="ege-uni-place">{place}</p>}
    <div className="catalog-badges">
      {university.is_state && <Badge>государственный</Badge>}
      {university.is_branch && <Badge>филиал</Badge>}
      {university.hostel && <Badge>общежитие</Badge>}
      {university.military_department && <Badge>военная кафедра</Badge>}
      {university.data_science && <Badge>Data Science</Badge>}
    </div>
  </a>;
}
