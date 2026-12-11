import React, { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Quiz from './Quiz.jsx';
import AccountDialog from './AccountDialog.jsx';
import CareerAssistant from './CareerAssistant.jsx';
import Profile from './Profile.jsx';
import { University } from './Universities.jsx';
import { CatalogSwitch } from './catalog/CatalogSwitch.jsx';
import { api } from './api.js';
import logo from './tbank-shield.svg';
import { policyLinks } from './policy-links.js';
import './style.css';

const PolicyDocument = lazy(() => import('./PolicyDocument.jsx'));
const Admin = lazy(() => import('./Admin.jsx'));
const adminRoutes = new Set(['/admin', '/admin/users', '/admin/metrics']);

function NotFound() {
  return <main className="shell not-found">
    <h1>404 — Страница не найдена</h1>
    <a className="button button-primary" href="/">На главную</a>
  </main>;
}

function Brand() {
  return <a className="brand" href="/" aria-label="Т-Будущее — главная"><img className="brand-icon" src={logo} width="34" height="34" alt="" />Т-Будущее</a>;
}

function Landing() {
  return <main className="shell landing">
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-content">
        <h1 id="hero-title">Найди свой<br />маршрут в ИТ</h1>
        <p className="hero-description">Поступление, олимпиады или первый проект? Заполни короткую анкету, сравни маршруты и составь свой план.</p>
        <a className="button button-primary hero-cta" href="/anketa">Подобрать маршрут</a>
      </div>
      <div className="hero-visual" aria-hidden="true"><img src="/route.webp" width="960" height="720" alt="" fetchPriority="high" /></div>
    </section>
    <section className="how-section" id="how" aria-labelledby="how-title">
      <h2 id="how-title">Как это работает</h2>
      <div className="steps">
        <article className="step-card">
          <span className="step-icon icon-list" aria-hidden="true" />
          <h3>Расскажи о себе</h3>
          <p>Укажи класс или курс, город и условия, которые важно учесть.</p>
        </article>
        <article className="step-card">
          <span className="step-icon icon-compare" aria-hidden="true" />
          <h3>Сравни маршруты</h3>
          <p>Сравни условия и нагрузку. Выбери подходящую стратегию.</p>
        </article>
        <article className="step-card">
          <span className="step-icon icon-check" aria-hidden="true" />
          <h3>Сделай первый шаг</h3>
          <p>Попробуй задачу из плана. Если цель изменится, обнови ответы и посмотри новый вариант.</p>
        </article>
      </div>
    </section>
    <section className="audience" id="audience" aria-labelledby="audience-title">
      <div>
        <h2 id="audience-title">Для школьников и студентов колледжей</h2>
        <p>Подойдёт, если только присматриваешься к ИТ или уже выбираешь, куда поступать и где получить первый опыт.</p>
      </div>
      <a className="button button-primary" href="/anketa">Пройти анкету <span aria-hidden="true">→</span></a>
    </section>
  </main>;
}

function App() {
  const [account, setAccount] = useState(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [hash, setHash] = useState(location.hash);
  const [signup, setSignup] = useState(false);
  const [savedDraftId, setSavedDraftId] = useState(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [quizScope, setQuizScope] = useState({ email: null, version: 0 });
  const dialog = useRef(null);
  const pendingProfile = useRef(null);
  const accountChanged = useRef(false);
  const accountEmail = account?.email ?? null;
  if (quizScope.email !== accountEmail) {
    setQuizScope({
      email: accountEmail,
      version: quizScope.version + (quizScope.email ? 1 : 0),
    });
  }
  const path = location.pathname.replace(/\/$/, '') || '/';
  const quizPage = path === '/anketa';
  const profilePage = path === '/profile';
  const assistantPage = path === '/assistant';
  const adminPath = hash.slice(1).replace(/\/$/, '');
  const adminPage = path === '/' && (adminPath === '/admin' || adminPath.startsWith('/admin/'));
  const universitiesPage = path === '/vuz';
  const spoPage = path === '/spo';
  const universityMatch = path.match(/^\/vuz\/([^/]+)$/);
  const policyTitle = Object.hasOwn(policyLinks, path) ? policyLinks[path] : null;
  const unknownHashRoute = path === '/' && hash.startsWith('#/') && adminPath !== '' && !adminPage;
  const notFound = unknownHashRoute || (path !== '/' && !quizPage && !profilePage && !assistantPage && !policyTitle && !universitiesPage && !spoPage && !universityMatch) ||
    (adminPage && (!adminRoutes.has(adminPath) || (!sessionLoading && account?.role !== 'admin')));

  useEffect(() => {
    let active = true;
    function refresh() {
      api('/session').then(session => {
        if (active && !accountChanged.current) setAccount(session.account);
      }).catch(() => {}).finally(() => {
        if (active) setSessionLoading(false);
      });
    }
    refresh();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    function updateHash() { setHash(location.hash); }
    window.addEventListener('hashchange', updateHash);
    return () => window.removeEventListener('hashchange', updateHash);
  }, []);

  useEffect(() => {
    if (!account?.email) return;
    let active = true;
    function refreshRole() {
      api('/session').then(({ account: current }) => {
        if (active) setAccount(previous => {
          if (previous?.email !== account.email) return previous;
          if (!current || current.email !== previous.email) return current;
          return previous.role === current.role ? previous : { ...previous, role: current.role };
        });
      }).catch(() => {});
    }
    const timer = setInterval(refreshRole, 30000);
    window.addEventListener('focus', refreshRole);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener('focus', refreshRole);
    };
  }, [account?.email]);

  useEffect(() => {
    document.title = notFound ? 'Страница не найдена — Т-Будущее'
      : adminPage ? 'Админка — Т-Будущее'
      : universitiesPage ? 'Вузы — Т-Будущее'
      : spoPage ? 'Колледжи — Т-Будущее'
      : universityMatch ? 'Вуз — Т-Будущее'
      : policyTitle ? policyTitle + ' — Т-Будущее'
      : quizPage ? 'Подобрать маршрут — Т-Будущее'
      : profilePage ? 'Профиль — Т-Будущее'
      : assistantPage ? 'Вузы и стажировки — Т-Будущее'
      : 'Т-Будущее — навигатор в ИТ';
  }, [notFound, adminPage, policyTitle, quizPage, profilePage, assistantPage, universitiesPage, spoPage, path]);

  useEffect(() => {
    if (path === '/' && adminPath === '/admin/catalog') location.replace('/vuz');
  }, [path, adminPath]);

  async function save(profile) {
    setBusy(true);
    setStatus('');
    try {
      const session = await api('/profile', 'PUT', profile);
      setAccount(session.account);
      if (profile.onboarding_id) setSavedDraftId(profile.onboarding_id);
      setStatus('План сохранён в твоём аккаунте.');
    } catch (failure) {
      if (failure.status === 401) setAccount(null);
      setStatus(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function login(session, onboarding) {
    accountChanged.current = true;
    setAccount(session.account);
    pendingProfile.current = null;
    if (onboarding) {
      setSavedDraftId(onboarding.onboarding_id);
      setStatus('План сохранён в твоём аккаунте.');
    }
  }

  const disableAdmin = useCallback(status => {
    setAccount(current => status === 401 ? null : current && { ...current, role: 'user' });
  }, []);

  function openLogin() {
    pendingProfile.current = null;
    setSignup(false);
    dialog.current.showModal();
  }

  function logout() {
    accountChanged.current = true;
    setAccount(null);
    setSavedDraftId(null);
    setStatus('');
  }

  return <>
    <header className="site-header">
      <div className="shell header-inner">
        <Brand />
        <nav className="header-nav" aria-label="Разделы">
          <a href="/vuz" aria-current={universitiesPage || universityMatch ? 'page' : undefined}>Вузы</a>
        </nav>
        <div className="header-actions">
          {account?.role === 'admin' && <a className="button button-outline" href="/#/admin" aria-current={adminPage ? 'page' : undefined}>Панель управления</a>}
          {account && !profilePage && <a className="button button-outline" href="/profile">Профиль</a>}
          <button className="button button-outline" type="button" disabled={busy} onClick={() => openLogin()}>
            {account ? 'Аккаунт' : 'Войти'}
          </button>
        </div>
      </div>
    </header>
    {path === '/' && adminPath === '/admin/catalog' ? <main className="shell admin-page" role="status">Перенаправляем в каталог…</main>
      : notFound ? <NotFound /> : adminPage && sessionLoading ? <main className="shell admin-page" role="status">Проверяем сессию…</main>
      : adminPage ? <Suspense fallback={<main className="shell admin-page" aria-busy="true">Загружаем админку…</main>}>
      <Admin path={adminPath} account={account} onDenied={disableAdmin} />
    </Suspense> : quizPage ? <Quiz key={quizScope.version} account={account} savedDraftId={savedDraftId} status={status} busy={busy} onInteract={() => setStatus('')} onSave={profile => {
      if (account) save(profile);
      else {
        pendingProfile.current = profile;
        setSignup(true);
        dialog.current.showModal();
      }
    }} /> : profilePage ? <Profile account={account} onRequestLogin={() => openLogin()} /> : assistantPage ? <main className="shell quiz-page">
      <a className="back-link" href="/">На главную</a>
      <CareerAssistant standalone />
    </main> : universitiesPage || spoPage ? <CatalogSwitch initialKind={spoPage ? 'spo' : 'vuz'} account={account} /> : universityMatch ? <University id={universityMatch[1]} /> : policyTitle ? <Suspense fallback={<main className="shell policy-page" aria-busy="true">Загружаем документ…</main>}>
      <PolicyDocument path={path} />
    </Suspense> : <Landing />}
    <footer className="site-footer">
      <div className="shell footer-inner">
        <Brand />
        <nav className="footer-policies" aria-label="Документы">
          {Object.entries(policyLinks).map(([url, label]) => <a href={url} key={url} aria-current={path === url ? 'page' : undefined}>{label}</a>)}
        </nav>
      </div>
    </footer>
    <AccountDialog dialogRef={dialog} account={account} onLogin={login} onLogout={logout} signup={signup} setSignup={setSignup} pendingProfile={pendingProfile} />
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
