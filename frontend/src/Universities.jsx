import React, { useEffect, useMemo, useState } from 'react';
import { api } from './api.js';
import {
  AdminPanel,
  Badge,
  Chip,
  EmptyState,
  ErrorState,
  Skeletons,
  SpecialtyPicker,
  money,
  numberFormat,
  plural,
  useDebounced,
} from './catalog/common.jsx';

/* --------------------------------------------------------------- список вузов */

const DEFAULT_FILTERS = {
  q: '',
  region: '',
  specialty: '',
  level: '',
  form: '',
  place_type: '',
  only_paid: false,
  exclude_branches: false,
  min_price: '',
  max_price: '',
  sort: 'programs',
  order: 'desc',
  page: 1,
};

const ALLOWED_SORTS = ['name', 'city', 'programs', 'specialties', 'places', 'min_cost', 'max_cost'];
const digitsOnly = value => (/^\d+$/.test(value || '') ? value : '');

function filtersFromLocation() {
  const params = new URLSearchParams(location.search);
  const sort = ALLOWED_SORTS.includes(params.get('sort')) ? params.get('sort') : DEFAULT_FILTERS.sort;
  return {
    ...DEFAULT_FILTERS,
    q: params.get('q') || '',
    region: params.get('region') || '',
    specialty: params.get('specialty') || '',
    level: params.get('level') || '',
    form: params.get('form') || '',
    place_type: params.get('place_type') || '',
    only_paid: params.get('only_paid') === '1',
    exclude_branches: params.get('exclude_branches') === '1',
    min_price: digitsOnly(params.get('min_price')),
    max_price: digitsOnly(params.get('max_price')),
    sort,
    order: params.get('order') === 'asc' ? 'asc' : 'desc',
    page: Math.max(1, Number(params.get('page')) || 1),
  };
}

function filtersToQuery(filters) {
  const params = new URLSearchParams();
  if (filters.q.trim()) params.set('q', filters.q.trim());
  if (filters.region) params.set('region', filters.region);
  if (filters.specialty) params.set('specialty', filters.specialty);
  if (filters.level) params.set('level', filters.level);
  if (filters.form) params.set('form', filters.form);
  if (filters.place_type) params.set('place_type', filters.place_type);
  if (filters.only_paid) params.set('only_paid', '1');
  if (filters.exclude_branches) params.set('exclude_branches', '1');
  if (filters.min_price !== '') params.set('min_price', filters.min_price);
  if (filters.max_price !== '') params.set('max_price', filters.max_price);
  if (filters.sort !== DEFAULT_FILTERS.sort) params.set('sort', filters.sort);
  if (filters.order !== DEFAULT_FILTERS.order) params.set('order', filters.order);
  if (filters.page > 1) params.set('page', String(filters.page));
  return params.toString();
}

export function Universities({ account }) {
  const [filters, setFilters] = useState(filtersFromLocation);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const debouncedQ = useDebounced(filters.q, 350);
  const debouncedMin = useDebounced(filters.min_price, 500);
  const debouncedMax = useDebounced(filters.max_price, 500);

  const requestQuery = useMemo(() => {
    const params = new URLSearchParams();
    if (debouncedQ.trim()) params.set('q', debouncedQ.trim());
    if (filters.region) params.set('region', filters.region);
    if (filters.specialty) params.set('specialty', filters.specialty);
    if (filters.level) params.set('level', filters.level);
    if (filters.form) params.set('form', filters.form);
    if (filters.place_type) params.set('place_type', filters.place_type);
    if (filters.only_paid) params.set('only_paid', 'true');
    if (filters.exclude_branches) params.set('exclude_branches', 'true');
    if (debouncedMin !== '') params.set('min_price', debouncedMin);
    if (debouncedMax !== '') params.set('max_price', debouncedMax);
    params.set('sort', filters.sort);
    params.set('order', filters.order);
    params.set('page', String(filters.page));
    params.set('size', '24');
    return params.toString();
  }, [
    debouncedQ, debouncedMin, debouncedMax, filters.region, filters.specialty, filters.level, filters.form,
    filters.place_type, filters.only_paid, filters.exclude_branches, filters.sort,
    filters.order, filters.page,
  ]);

  useEffect(() => {
    document.title = 'Вузы — Т-Будущее';
  }, []);

  useEffect(() => {
    const query = filtersToQuery(filters);
    history.replaceState(null, '', `/vuz${query ? `?${query}` : ''}`);
  }, [filters]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api(`/universities?${requestQuery}`)
      .then(payload => { if (!cancelled) setData(payload); })
      .catch(failure => { if (!cancelled) setError(failure.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [requestQuery, reload]);

  const facets = data?.facets;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pages = data?.pages ?? 0;
  const specialtyName = code => facets?.specialties?.find(item => item.code === code)?.name || code;
  const activeFilters = [
    filters.region && `регион: ${filters.region}`,
    filters.specialty && `специальность: ${specialtyName(filters.specialty)}`,
    filters.level && `уровень: ${filters.level}`,
    filters.form && `форма: ${filters.form}`,
    filters.place_type && `места: ${filters.place_type}`,
    filters.only_paid && 'только платные',
    filters.exclude_branches && 'без филиалов',
  ].filter(Boolean);
  const activeFilterCount = activeFilters.length + (filters.q.trim() ? 1 : 0);

  function update(patch) {
    setFilters(current => ({ ...current, ...patch, page: patch.page ?? 1 }));
  }

  function toggle(key) {
    setFilters(current => ({ ...current, [key]: !current[key], page: 1 }));
  }

  function reset() {
    setFilters({ ...DEFAULT_FILTERS });
  }

  return <>
    <section className="catalog-head" aria-labelledby="catalog-title">
      <div className="catalog-head-text">
        <p className="catalog-eyebrow">Навигатор вузов</p>
        <h1 id="catalog-title">Все вузы России</h1>
        <p className="catalog-lede">
          Специальности, формы обучения, количество мест и стоимость года обучения.
          Данные — с портала Госуслуг.
        </p>
        {!loading && !error && <p className="catalog-total" aria-live="polite">
          Найдено <strong>{numberFormat.format(total)}</strong> {plural(total, 'вуз', 'вуза', 'вузов')}
        </p>}
        <p className="catalog-ege-link">
          <a href="/vuz/ege">Подобрать специальности по баллам ЕГЭ <span aria-hidden="true">→</span></a>
        </p>
      </div>
      <AdminPanel kind="vuz" account={account} onChanged={name => {
        if (name) setFilters(current => ({ ...current, q: name, page: 1 }));
        setReload(value => value + 1);
      }} />
    </section>

    <section className="catalog-toolbar" aria-label="Поиск и фильтры">
      <div className="catalog-search">
        <span className="catalog-search-icon" aria-hidden="true" />
        <input
          type="search"
          value={filters.q}
          onChange={event => update({ q: event.target.value })}
          placeholder="Название вуза или город"
          aria-label="Поиск по названию вуза или городу"
          maxLength={120}
        />
      </div>

      <button
        type="button"
        className="catalog-filters-toggle"
        aria-expanded={filtersOpen}
        aria-controls="vuz-filters"
        onClick={() => setFiltersOpen(value => !value)}
      >
        Фильтры{activeFilterCount > 0 ? ` · ${activeFilterCount}` : ''}
        <span aria-hidden="true">{filtersOpen ? '×' : '↓'}</span>
      </button>
      <div id="vuz-filters" className={`catalog-filters${filtersOpen ? ' is-open' : ''}`}>
        <label className="catalog-select">
          <span>Регион</span>
          <select value={filters.region} onChange={event => update({ region: event.target.value })}>
            <option value="">Все регионы</option>
            {(facets?.regions ?? []).map(item => <option key={item.name} value={item.name}>{item.name}</option>)}
          </select>
        </label>
        <div className="catalog-select catalog-select-specialty">
          <span>Специальность</span>
          <SpecialtyPicker
            value={filters.specialty}
            options={facets?.specialties ?? []}
            onChange={code => update({ specialty: code })}
          />
        </div>
        <label className="catalog-select">
          <span>Уровень</span>
          <select value={filters.level} onChange={event => update({ level: event.target.value })}>
            <option value="">Любой</option>
            {(facets?.levels ?? []).map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label className="catalog-select">
          <span>Форма</span>
          <select value={filters.form} onChange={event => update({ form: event.target.value })}>
            <option value="">Любая</option>
            {(facets?.forms ?? []).map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label className="catalog-select">
          <span>Тип мест</span>
          <select value={filters.place_type} onChange={event => update({ place_type: event.target.value })}>
            <option value="">Любой</option>
            {(facets?.place_types ?? []).map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <div className="catalog-price">
          <span>Цена за год, ₽</span>
          <div className="catalog-price-row">
            <input
              type="number" inputMode="numeric" min="0" step="10000"
              value={filters.min_price}
              onChange={event => update({ min_price: event.target.value.replace(/\D/g, '') })}
              placeholder="от" aria-label="Минимальная цена"
            />
            <span aria-hidden="true">—</span>
            <input
              type="number" inputMode="numeric" min="0" step="10000"
              value={filters.max_price}
              onChange={event => update({ max_price: event.target.value.replace(/\D/g, '') })}
              placeholder="до" aria-label="Максимальная цена"
            />
          </div>
        </div>
        <button
          type="button"
          className={`catalog-toggle${filters.only_paid ? ' is-active' : ''}`}
          aria-pressed={filters.only_paid}
          onClick={() => toggle('only_paid')}
        >
          Только платные
        </button>
        <button
          type="button"
          className={`catalog-toggle${filters.exclude_branches ? ' is-active' : ''}`}
          aria-pressed={filters.exclude_branches}
          onClick={() => toggle('exclude_branches')}
        >
          Без филиалов
        </button>
      </div>

      <div className="catalog-subbar">
        <p className="catalog-active" aria-live="polite">
          {activeFilters.length > 0
            ? activeFilters.join(' · ')
            : 'Показаны вузы с загруженными специальностями'}
        </p>
        <div className="catalog-sort">
          <label>
            <span>Сортировка</span>
            <select
              value={`${filters.sort}:${filters.order}`}
              onChange={event => {
                const [sort, order] = event.target.value.split(':');
                update({ sort, order });
              }}
            >
              <option value="programs:desc">Больше программ</option>
              <option value="specialties:desc">Больше специальностей</option>
              <option value="places:desc">Больше мест</option>
              <option value="min_cost:asc">Цена: сначала дешёвые</option>
              <option value="min_cost:desc">Цена: сначала дорогие</option>
              <option value="name:asc">По названию</option>
              <option value="city:asc">По городу</option>
            </select>
          </label>
          {(activeFilters.length > 0 || filters.q) && <button type="button" className="text-button" onClick={reset}>Сбросить</button>}
        </div>
      </div>
    </section>

    {error ? <ErrorState message={error} onRetry={() => setReload(value => value + 1)} />
      : loading && !data ? <Skeletons /> : <>
        <div className="catalog-grid" aria-busy={loading}>
          {items.map(item => {
            const card = <>
              <div className="catalog-card-head">
                <h2>{item.name}</h2>
                {!item.manual && <span className="catalog-card-arrow" aria-hidden="true">→</span>}
              </div>
              <p className="catalog-card-place">{item.city || 'Город не указан'}{item.region && item.region !== item.city ? `, ${item.region}` : ''}</p>
              <div className="catalog-badges">
                {item.manual && <Badge tone="manual">добавлен вручную</Badge>}
                {item.is_state && <Badge>государственный</Badge>}
                {item.is_branch && <Badge>филиал</Badge>}
                {item.hostel && <Badge>общежитие</Badge>}
                {item.military_department && <Badge>военная кафедра</Badge>}
              </div>
              <dl className="catalog-card-stats">
                <div><dt>Специальностей</dt><dd>{numberFormat.format(item.specialties)}</dd></div>
                <div><dt>Программ</dt><dd>{numberFormat.format(item.programs)}</dd></div>
                <div><dt>Мест</dt><dd>{numberFormat.format(item.places)}</dd></div>
              </dl>
              <div className="catalog-card-foot">
                {item.min_cost != null
                  ? <><span className="catalog-price-value">от {money(item.min_cost)}</span><span className="catalog-price-note">за год</span></>
                  : <span className="catalog-price-note">{item.programs > 0 ? 'бюджетные места' : 'нет данных о программах'}</span>}
              </div>
            </>;
            return item.manual
              ? <article className="catalog-card catalog-card-manual" key={item.key}>{card}</article>
              : <a className="catalog-card" href={`/vuz/${item.id}`} key={item.key}>{card}</a>;
          })}
        </div>
        {!loading && items.length === 0 && <EmptyState
          title="Ничего не нашлось"
          hint="Попробуй изменить запрос или сбросить фильтры."
        />}
        {pages > 1 && <nav className="catalog-pagination" aria-label="Страницы">
          <button className="button button-outline" type="button" disabled={filters.page <= 1 || loading}
            onClick={() => setFilters(current => ({ ...current, page: current.page - 1 }))}>Назад</button>
          <span>Страница {filters.page} из {pages}</span>
          <button className="button button-outline" type="button" disabled={filters.page >= pages || loading}
            onClick={() => setFilters(current => ({ ...current, page: current.page + 1 }))}>Дальше</button>
        </nav>}
      </>}
  </>;
}

/* ------------------------------------------------------------------- вуз */

export function University({ id }) {
  const [payload, setPayload] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [status, setStatus] = useState(null);

  useEffect(() => {
    if (!/^\d+$/.test(String(id))) {
      setError('Такого вуза нет в выгрузке.');
      setStatus(404);
      setLoading(false);
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    api(`/universities/${encodeURIComponent(id)}`)
      .then(value => {
        if (cancelled) return;
        setPayload(value);
        document.title = `${value.university.name || value.university.short_title} — Т-Будущее`;
      })
      .catch(failure => { if (!cancelled) { setError(failure.message); setStatus(failure.status); } })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [id]);

  if (loading) return <main className="shell catalog-page" aria-busy="true">
    <a className="back-link" href="/vuz">← Все вузы</a>
    <div className="catalog-card catalog-skeleton" style={{ marginTop: 20 }}>
      <div className="skeleton-line skeleton-line-lg" />
      <div className="skeleton-line" />
      <div className="skeleton-line skeleton-line-sm" />
    </div>
  </main>;

  if (error) return <main className="shell catalog-page">
    <a className="back-link" href="/vuz">← Все вузы</a>
    <ErrorState
      title={status === 404 ? 'Вуз не найден' : undefined}
      message={status === 404 ? 'Такого вуза нет в выгрузке.' : error}
    />
  </main>;

  return <main className="shell catalog-page">
    <a className="back-link" href="/vuz">← Все вузы</a>
    <UniversityView payload={payload} />
  </main>;
}

function UniversityView({ payload }) {
  const { university, stats, links, programs } = payload;
  const title = university.name || university.short_title;
  const paidCount = programs.filter(item => item.cost_of_study > 0).length;

  return <>
    <section className="uni-hero">
      <div className="uni-hero-main">
        <p className="catalog-eyebrow">{university.city || 'Город не указан'}{university.region && university.region !== university.city ? `, ${university.region}` : ''}</p>
        <h1>{title}</h1>
        {university.full_title && university.full_title !== title && <p className="uni-full-title">{university.full_title}</p>}
        <div className="catalog-badges uni-badges">
          {university.is_state && <Badge>государственный</Badge>}
          {university.is_branch && <Badge>филиал{university.parent_name ? ` · ${university.parent_name}` : ''}</Badge>}
          {university.hostel && <Badge>общежитие{university.hostel_capacity ? ` · ${university.hostel_capacity} мест` : ''}</Badge>}
          {university.military_department && <Badge>военная кафедра</Badge>}
          {university.internship && <Badge>стажировки</Badge>}
          {university.scientific_laboratory && <Badge>научные лаборатории</Badge>}
          {university.partner_projects && <Badge>проекты с партнёрами</Badge>}
          {university.special_scholarships && <Badge>особые стипендии</Badge>}
        </div>
        <div className="uni-contacts">
          {university.site && <a href={university.site} target="_blank" rel="noopener noreferrer">Сайт вуза ↗</a>}
          {university.email && <a href={`mailto:${university.email}`}>{university.email}</a>}
          {university.phone && <a href={`tel:${university.phone.replace(/[^+\d]/g, '')}`}>{university.phone}</a>}
          {university.card_url && <a href={university.card_url} target="_blank" rel="noopener noreferrer">На Госуслугах ↗</a>}
        </div>
        {university.address && <p className="uni-address">{university.address}</p>}
      </div>
      <dl className="uni-stats">
        <div><dt>Специальностей</dt><dd>{numberFormat.format(stats.specialties)}</dd></div>
        <div><dt>Программ</dt><dd>{numberFormat.format(stats.programs)}</dd></div>
        <div><dt>Мест</dt><dd>{numberFormat.format(stats.places)}</dd></div>
        <div>
          <dt>Цена за год</dt>
          <dd>{stats.min_cost != null
            ? <>{money(stats.min_cost)}<span className="uni-stats-note">до {money(stats.max_cost)}</span></>
            : '—'}</dd>
        </div>
      </dl>
    </section>

    {university.education_levels?.length > 0 && <div className="uni-levels">
      <span className="uni-levels-label">Уровни:</span>
      {university.education_levels.map(level => <Chip key={level}>{level}</Chip>)}
    </div>}

    {links.length > 0 && <details className="uni-links">
      <summary>Полезные ссылки приёмной кампании <span className="muted">({links.length})</span></summary>
      <ul>
        {links.map(link => <li key={link.key}>
          <a href={link.url} target="_blank" rel="noopener noreferrer">{linkLabel(link.key)} ↗</a>
        </li>)}
      </ul>
    </details>}

    <Specialties programs={programs} paidCount={paidCount} />
  </>;
}

const LINK_LABELS = {
  urlUniversityAdmissionRulesBase: 'Правила приёма — бакалавриат/специалитет',
  urlUniversityAdmissionRulesSpec: 'Правила приёма — магистратура',
  urlUniversityAdmissionRulesAsp: 'Правила приёма — аспирантура',
  urlListAchievementsBase: 'Учитываемые достижения — бакалавриат/специалитет',
  urlListAchievementsSpec: 'Учитываемые достижения — магистратура',
  urlListAchievementsAsp: 'Учитываемые достижения — аспирантура',
  urlProcedureAppealBase: 'Апелляции — бакалавриат/специалитет',
  urlProcedureAppealSpec: 'Апелляции — магистратура',
  urlProcedureAppealAsp: 'Апелляции — аспирантура',
  urlOlympiadsSpecialtiesBase: 'Олимпиады по специальностям',
  urlOlympiadsSubjectsBase: 'Олимпиады по предметам',
  urlRulesAdmissionMilitaryDepartment: 'Военная кафедра',
  urlScientificLaboratory: 'Научные лаборатории',
  urlSpecialScholarShips: 'Стипендии',
  urlPartnerProjects: 'Проекты с партнёрами',
  urlGrantingSpecialRightsBase: 'Особые права',
  urlInternshipBase: 'Стажировки',
  urlInternshipSpec: 'Стажировки — магистратура',
  urlInternshipAsp: 'Стажировки — аспирантура',
  vkUrl: 'ВКонтакте',
};

function linkLabel(key) {
  return LINK_LABELS[key] || 'Ссылка';
}

const DETAIL_SORTS = {
  name: (a, b) => (a.specialty || '').localeCompare(b.specialty || '', 'ru'),
  min_cost: (a, b) => (a.minCost ?? Infinity) - (b.minCost ?? Infinity),
  min_cost_desc: (a, b) => (b.minCost ?? -1) - (a.minCost ?? -1),
  places: (a, b) => b.places - a.places,
};

function Specialties({ programs, paidCount }) {
  const [query, setQuery] = useState('');
  const [level, setLevel] = useState('');
  const [form, setForm] = useState('');
  const [placeType, setPlaceType] = useState('');
  const [onlyPaid, setOnlyPaid] = useState(false);
  const [sort, setSort] = useState('name');
  const [open, setOpen] = useState(() => new Set());

  const levels = useMemo(() => unique(programs.map(item => item.level)), [programs]);
  const forms = useMemo(() => unique(programs.map(item => item.education_form)), [programs]);
  const placeTypes = useMemo(() => unique(programs.map(item => item.place_type)), [programs]);
  const hasMerged = useMemo(
    () => programs.some(item => item.source_count > 1),
    [programs],
  );

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return programs.filter(item => {
      if (level && item.level !== level) return false;
      if (form && item.education_form !== form) return false;
      if (placeType && item.place_type !== placeType) return false;
      if (onlyPaid && !(item.cost_of_study > 0)) return false;
      if (!needle) return true;
      const haystack = [item.specialty_code, item.specialty, item.directions, item.program_names]
        .filter(Boolean).join(' ').toLowerCase();
      return haystack.includes(needle);
    });
  }, [programs, query, level, form, placeType, onlyPaid]);

  const groups = useMemo(() => groupBySpecialty(filtered), [filtered]);
  const sortedGroups = useMemo(() => {
    const comparator = DETAIL_SORTS[sort] || DETAIL_SORTS.name;
    return [...groups].sort(comparator);
  }, [groups, sort]);

  function toggleGroup(code) {
    setOpen(current => {
      const next = new Set(current);
      if (next.has(code)) next.delete(code); else next.add(code);
      return next;
    });
  }

  function reset() {
    setQuery(''); setLevel(''); setForm(''); setPlaceType(''); setOnlyPaid(false); setSort('name');
  }

  const hasFilters = Boolean(query || level || form || placeType || onlyPaid);

  return <section className="spec-section" aria-labelledby="spec-title">
    <div className="spec-head">
      <h2 id="spec-title">Специальности и цены</h2>
      <p className="muted" aria-live="polite">
        {numberFormat.format(groups.length)} {plural(groups.length, 'специальность', 'специальности', 'специальностей')}
        {' · '}{numberFormat.format(filtered.length)} {plural(filtered.length, 'программа', 'программы', 'программ')}
        {paidCount > 0 && <> · {numberFormat.format(filtered.filter(item => item.cost_of_study > 0).length)} с ценой</>}
      </p>
      {hasMerged && <p className="spec-note muted">
        Одинаковые предложения объединены, места суммированы.
      </p>}
    </div>

    {programs.length === 0
      ? <EmptyState title="Специальности пока не загружены" hint="Для этого вуза данные о программах ещё не выгружены." />
      : <>
        <div className="spec-toolbar">
          <div className="catalog-search catalog-search-sm">
            <span className="catalog-search-icon" aria-hidden="true" />
            <input
              type="search" value={query} onChange={event => setQuery(event.target.value)}
              placeholder="Специальность, код или направление" aria-label="Поиск по специальностям"
            />
          </div>
          <div className="spec-filters">
            <label className="catalog-select">
              <span>Уровень</span>
              <select value={level} onChange={event => setLevel(event.target.value)}>
                <option value="">Любой</option>
                {levels.map(name => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
            <label className="catalog-select">
              <span>Форма</span>
              <select value={form} onChange={event => setForm(event.target.value)}>
                <option value="">Любая</option>
                {forms.map(name => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
            <label className="catalog-select">
              <span>Места</span>
              <select value={placeType} onChange={event => setPlaceType(event.target.value)}>
                <option value="">Любые</option>
                {placeTypes.map(name => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
            <label className="catalog-select">
              <span>Сортировка</span>
              <select value={sort} onChange={event => setSort(event.target.value)}>
                <option value="name">По названию</option>
                <option value="min_cost">Цена: дешёвые</option>
                <option value="min_cost_desc">Цена: дорогие</option>
                <option value="places">Больше мест</option>
              </select>
            </label>
            <button
              type="button"
              className={`catalog-toggle${onlyPaid ? ' is-active' : ''}`}
              aria-pressed={onlyPaid}
              onClick={() => setOnlyPaid(value => !value)}
            >
              С ценой
            </button>
            {hasFilters && <button type="button" className="text-button" onClick={reset}>Сбросить</button>}
          </div>
        </div>

        {sortedGroups.length === 0
          ? <EmptyState title="Ничего не нашлось" hint="Попробуй другой запрос или сбрось фильтры." />
          : <div className="spec-list">
            {sortedGroups.map(group => {
              const expanded = open.has(group.code);
              return <article className="spec-card" key={group.code || group.name}>
                <button
                  type="button" className="spec-card-head" aria-expanded={expanded}
                  onClick={() => toggleGroup(group.code || group.name)}
                >
                  <div className="spec-card-title">
                    {group.code && <span className="spec-code">{group.code}</span>}
                    <h3>{group.name}</h3>
                  </div>
                  <div className="spec-card-meta">
                    <span>{numberFormat.format(group.offers.length)} {plural(group.offers.length, 'программа', 'программы', 'программ')}</span>
                    <span>{numberFormat.format(group.places)} {plural(group.places, 'место', 'места', 'мест')}</span>
                    <span className="spec-price">{group.minCost != null ? `от ${money(group.minCost)}` : 'бюджет'}</span>
                    <span className={`spec-chevron${expanded ? ' is-open' : ''}`} aria-hidden="true" />
                  </div>
                </button>
                {group.ege.length > 0 && <div className="spec-ege">
                  <span className="spec-ege-badge">ЕГЭ</span>
                  <div className="spec-ege-list">
                    {group.ege.map(item => <div className="spec-ege-item" key={item.level || 'all'}>
                      {item.level && <span className="spec-ege-level">{item.level}</span>}
                      <span className="spec-ege-subjects">
                        {item.subjects.map(subject => <span className="spec-ege-subject" key={subject.id}>
                          {subject.name}
                        </span>)}
                      </span>
                    </div>)}
                  </div>
                  <span className="spec-ege-source">из кэша подбора</span>
                </div>}
                {expanded && <div className="spec-offers">
                  {group.offers.map(offer => <div className="spec-offer" key={offer.id}>
                    <div className="spec-offer-main">
                      <div className="spec-offer-tags">
                        <Chip>{offer.level || 'Уровень не указан'}</Chip>
                        <Chip>{offer.education_form || 'Форма не указана'}</Chip>
                        <Chip tone={offer.place_type === 'Платные места' ? 'paid' : 'neutral'}>
                          {offer.place_type || 'Тип мест не указан'}
                        </Chip>
                        {offer.source_count > 1 && <Chip tone="accent">
                          объединено {numberFormat.format(offer.source_count)}
                        </Chip>}
                        {offer.data_science && <Chip tone="accent">Data Science</Chip>}
                      </div>
                      {(offer.directions || offer.program_names) && <p className="spec-offer-detail">
                        {offer.directions || offer.program_names}
                      </p>}
                      <div className="spec-offer-flags">
                        {offer.attaching_portfolio && <span>портфолио</span>}
                        {offer.medical_examination && <span>медосмотр</span>}
                        {offer.for_foreigners && <span>для иностранцев</span>}
                        {offer.only_for_vo && <span>только для ВО</span>}
                        {offer.only_for_spo && <span>только для СПО</span>}
                      </div>
                    </div>
                    <div className="spec-offer-numbers">
                      <div><span>Мест</span><strong>{numberFormat.format(offer.number_places ?? 0)}</strong></div>
                      <div>
                        <span>Цена за год</span>
                        <strong>{offer.cost_of_study > 0
                          ? money(offer.cost_of_study)
                          : offer.place_type === 'Платные места' ? 'не указана' : 'бюджет'}</strong>
                      </div>
                    </div>
                  </div>)}
                </div>}
              </article>;
            })}
          </div>}
      </>}
  </section>;
}

function groupBySpecialty(programs) {
  const map = new Map();
  for (const item of programs) {
    const key = item.specialty_code || item.specialty || '—';
    if (!map.has(key)) {
      map.set(key, {
        code: item.specialty_code,
        name: item.specialty || 'Специальность не указана',
        offers: [],
        places: 0,
        minCost: null,
        egeByLevel: new Map(),
        ege: [],
      });
    }
    const group = map.get(key);
    group.offers.push(item);
    group.places += item.number_places ?? 0;
    if (item.cost_of_study > 0) {
      group.minCost = group.minCost == null ? item.cost_of_study : Math.min(group.minCost, item.cost_of_study);
    }
    if (item.entrance_subjects?.length > 0) {
      const level = item.level || '';
      if (!group.egeByLevel.has(level)) group.egeByLevel.set(level, new Map());
      const subjects = group.egeByLevel.get(level);
      for (const subject of item.entrance_subjects) {
        if (subject?.id != null && subject.name) subjects.set(subject.id, subject.name);
      }
    }
  }
  for (const group of map.values()) {
    group.ege = compactEge(group.egeByLevel);
  }
  return [...map.values()];
}

function compactEge(egeByLevel) {
  const entries = [...egeByLevel.entries()].map(([level, subjects]) => ({
    level,
    subjects: [...subjects.entries()].map(([id, name]) => ({ id, name })),
  }));
  if (entries.length === 0) return [];
  const signature = subjects => subjects.map(subject => subject.id).sort((a, b) => a - b).join(',');
  const first = signature(entries[0].subjects);
  if (entries.every(item => signature(item.subjects) === first)) {
    return [{ level: null, subjects: entries[0].subjects }];
  }
  return entries;
}

function unique(values) {
  return [...new Set(values.filter(Boolean))];
}
