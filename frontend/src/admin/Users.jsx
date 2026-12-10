import React, { useEffect, useState } from 'react';

export default function AdminUsers({ request, email, onDenied }) {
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
