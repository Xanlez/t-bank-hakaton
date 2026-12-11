import React, { useEffect, useMemo, useState } from 'react';
import { api } from './api.js';
import {
  AdminPanel,
  Badge,
  EmptyState,
  ErrorState,
  Skeletons,
  money,
  numberFormat,
  plural,
  useDebounced,
} from './catalog/common.jsx';

const DEFAULT_FILTERS = {
  q: '',
  region: '',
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
  return {
    ...DEFAULT_FILTERS,
    q: params.get('q') || '',
    region: params.get('region') || '',
    only_paid: params.get('only_paid') === '1',
    exclude_branches: params.get('exclude_branches') === '1',
    min_price: digitsOnly(params.get('min_price')),
    max_price: digitsOnly(params.get('max_price')),
    sort: ALLOWED_SORTS.includes(params.get('sort')) ? params.get('sort') : DEFAULT_FILTERS.sort,
    order: params.get('order') === 'asc' ? 'asc' : 'desc',
    page: Math.max(1, Number(params.get('page')) || 1),
  };
}

function filtersToQuery(filters) {
  const params = new URLSearchParams();
  if (filters.q.trim()) params.set('q', filters.q.trim());
  if (filters.region) params.set('region', filters.region);
  if (filters.only_paid) params.set('only_paid', '1');
  if (filters.exclude_branches) params.set('exclude_branches', '1');
  if (filters.min_price !== '') params.set('min_price', filters.min_price);
  if (filters.max_price !== '') params.set('max_price', filters.max_price);
  if (filters.sort !== DEFAULT_FILTERS.sort) params.set('sort', filters.sort);
  if (filters.order !== DEFAULT_FILTERS.order) params.set('order', filters.order);
  if (filters.page > 1) params.set('page', String(filters.page));
  return params.toString();
}

export function Colleges({ account }) {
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
    debouncedQ, debouncedMin, debouncedMax, filters.region, filters.only_paid,
    filters.exclude_branches, filters.sort, filters.order, filters.page,
  ]);

  useEffect(() => {
    const query = filtersToQuery(filters);
    history.replaceState(null, '', `/spo${query ? `?${query}` : ''}`);
  }, [filters]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api(`/colleges?${requestQuery}`)
      .then(payload => { if (!cancelled) setData(payload); })
      .catch(failure => { if (!cancelled) setError(failure.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [requestQuery, reload]);

  const activeFilterCount = [
    filters.region, filters.only_paid, filters.exclude_branches,
    filters.min_price, filters.max_price,
  ].filter(Boolean).length;
  const facets = data?.facets;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pages = data?.pages ?? 0;

  function update(patch) {
    setFilters(current => ({ ...current, ...patch, page: patch.page ?? 1 }));
  }

  function toggle(key) {
    setFilters(current => ({ ...current, [key]: !current[key], page: 1 }));
  }

  return <>
    <section className="catalog-head" aria-labelledby="colleges-title">
      <div className="catalog-head-text">
        <p className="catalog-eyebrow">Навигатор СПО</p>
        <h1 id="colleges-title">Колледжи и техникумы</h1>
        <p className="catalog-lede">
          Специальности среднего профессионального образования, количество мест
          и стоимость обучения. Данные — с портала Госуслуг.
        </p>
        {!loading && !error && <p className="catalog-total" aria-live="polite">
          Найдено <strong>{numberFormat.format(total)}</strong> {plural(total, 'организация', 'организации', 'организаций')}
        </p>}
      </div>
      <AdminPanel kind="spo" account={account} onChanged={name => {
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
          placeholder="Название колледжа или город"
          aria-label="Поиск по названию колледжа или городу"
          maxLength={120}
        />
      </div>

      <button
        type="button"
        className="catalog-filters-toggle"
        aria-expanded={filtersOpen}
        aria-controls="spo-filters"
        onClick={() => setFiltersOpen(value => !value)}
      >
        Фильтры{activeFilterCount > 0 ? ` · ${activeFilterCount}` : ''}
        <span aria-hidden="true">{filtersOpen ? '×' : '↓'}</span>
      </button>
      <div id="spo-filters" className={`catalog-filters${filtersOpen ? ' is-open' : ''}`}>
        <label className="catalog-select">
          <span>Регион</span>
          <select value={filters.region} onChange={event => update({ region: event.target.value })}>
            <option value="">Все регионы</option>
            {(facets?.regions ?? []).map(item => <option key={item.name} value={item.name}>{item.name}</option>)}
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
          {filters.region ? `регион: ${filters.region}` : 'Показаны организации с загруженными специальностями'}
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
        </div>
      </div>
    </section>

    {error ? <ErrorState message={error} onRetry={() => setReload(value => value + 1)} />
      : loading && !data ? <Skeletons /> : <>
        <div className="catalog-grid catalog-grid-colleges" aria-busy={loading}>
          {items.map(item => <article className="catalog-card catalog-card-static" key={item.key ?? item.id}>
            <div className="catalog-card-head">
              <h2>{item.name}</h2>
            </div>
            <p className="catalog-card-place">
              {item.city && item.city !== '-' ? item.city : 'Город не указан'}
              {item.region && item.region !== item.city ? `, ${item.region}` : ''}
            </p>
            <div className="catalog-badges">
              {item.manual && <Badge tone="manual">добавлен вручную</Badge>}
              {item.is_branch && <Badge>филиал</Badge>}
              {item.hostel && <Badge>общежитие</Badge>}
              {item.has_budget_places && <Badge>бюджетные места</Badge>}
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
          </article>)}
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
