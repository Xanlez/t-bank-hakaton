import React, { useEffect, useState } from 'react';
import { CatalogTabs } from './common.jsx';
import { Universities } from '../Universities.jsx';
import { Colleges } from '../Colleges.jsx';

const TITLES = { vuz: 'Вузы — Т-Будущее', spo: 'Колледжи — Т-Будущее' };

export function CatalogSwitch({ initialKind, account }) {
  const [kind, setKind] = useState(initialKind);
  const [direction, setDirection] = useState('next');

  useEffect(() => {
    document.title = TITLES[kind];
  }, [kind]);

  useEffect(() => {
    function onPopState() {
      const next = location.pathname === '/spo' ? 'spo' : 'vuz';
      setDirection(next === 'vuz' ? 'prev' : 'next');
      setKind(next);
    }
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  function select(next) {
    if (next === kind) return;
    setDirection(next === 'spo' ? 'next' : 'prev');
    history.pushState(null, '', next === 'spo' ? '/spo' : '/vuz');
    setKind(next);
  }

  return <main className="shell catalog-page">
    <CatalogTabs active={kind} onSelect={select} />
    <div className={`catalog-view catalog-view-${direction}`} key={kind}>
      {kind === 'vuz'
        ? <Universities account={account} />
        : <Colleges account={account} />}
    </div>
  </main>;
}
