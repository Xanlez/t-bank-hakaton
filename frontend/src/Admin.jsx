import React, { useCallback, useState } from 'react';
import { api } from './api.js';
import CatalogTab, { kinds } from './admin/Catalog.jsx';
import AdminUsers from './admin/Users.jsx';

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
      {path === '/admin' ? <h1>Панель управления</h1> : <a className="back-link" href="/#/admin">Панель управления</a>}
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
