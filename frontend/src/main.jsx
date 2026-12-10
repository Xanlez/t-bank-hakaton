import React, { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Quiz from './Quiz.jsx';
import Profile from './Profile.jsx';
import { api } from './api.js';
import logo from './tbank-shield.svg';
import { policyLinks } from './policy-links.js';
import './style.css';

const PolicyDocument = lazy(() => import('./PolicyDocument.jsx'));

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

function AccountDialog({ dialogRef, account, onLogin, onLogout, signup, setSignup, pendingProfile }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    const credentials = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError('');
    try {
      const onboarding = pendingProfile.current;
      if (onboarding) credentials.onboarding = onboarding;
      const session = await api(signup ? '/register' : '/login', 'POST', credentials);
      dialogRef.current.close();
      onLogin(session, onboarding);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    setError('');
    try {
      await api('/logout', 'POST');
      dialogRef.current.close();
      onLogout();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <dialog className="auth-dialog" ref={dialogRef} aria-labelledby="auth-title" onCancel={event => {
    if (busy) event.preventDefault();
  }} onClose={() => {
    setSignup(false);
    setError('');
    dialogRef.current.querySelector('form')?.reset();
  }}>
    <button className="close-button" onClick={() => dialogRef.current.close()} type="button" disabled={busy} aria-label="Закрыть">×</button>
    {account ? <>
      <h2 id="auth-title">Твой аккаунт</h2>
      <p className="muted account-email">{account.email}</p>
      <a className="button button-primary full-width" href="/profile">Открыть профиль</a>
      <a className="button button-outline full-width account-link" href="/anketa">Открыть анкету</a>
      <button className="text-button auth-switch" onClick={logout} disabled={busy} type="button">Выйти из аккаунта</button>
    </> : <>
      <h2 id="auth-title">{signup ? 'Создать аккаунт' : 'Вход в Т-Будущее'}</h2>
      <p className="muted">Сохрани план, чтобы вернуться к нему позже.</p>
      <form onSubmit={submit}>
        <label>Электронная почта<input type="email" name="email" autoComplete="email" maxLength={254} placeholder="name@example.ru" required /></label>
        <label>Пароль<input type="password" name="password" autoComplete={signup ? 'new-password' : 'current-password'} minLength={signup ? 10 : undefined} maxLength={128} placeholder={signup ? 'Не меньше 10 символов' : undefined} required /></label>
        {signup && <p className="form-policy-links">
          <a href="/privacy" target="_blank" rel="noopener">Политика обработки персональных данных</a>
        </p>}
        {error && <p className="field-error" role="alert">{error}</p>}
        <button className="button button-primary full-width" type="submit" disabled={busy}>{signup ? 'Зарегистрироваться' : 'Войти'}</button>
      </form>
      <button className="text-button auth-switch" type="button" disabled={busy} onClick={() => { setSignup(!signup); setError(''); }}>{signup ? 'Уже есть аккаунт? Войти' : 'Создать аккаунт'}</button>
    </>}
    {account && error && <p className="field-error" role="alert">{error}</p>}
  </dialog>;
}

function App() {
  const [account, setAccount] = useState(null);
  const [signup, setSignup] = useState(false);
  const [savedDraftId, setSavedDraftId] = useState(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [quizKey, setQuizKey] = useState(0);
  const dialog = useRef(null);
  const pendingProfile = useRef(null);
  const accountChanged = useRef(false);
  const path = location.pathname.replace(/\/$/, '') || '/';
  const quizPage = path === '/anketa';
  const profilePage = path === '/profile';
  const policyTitle = Object.hasOwn(policyLinks, path) ? policyLinks[path] : null;

  useEffect(() => {
    api('/session').then(session => {
      if (!accountChanged.current) setAccount(session.account);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    if (policyTitle) document.title = policyTitle + ' — Т-Будущее';
    if (quizPage) document.title = 'Подобрать маршрут — Т-Будущее';
    if (profilePage) document.title = 'Профиль — Т-Будущее';
  }, [policyTitle, quizPage, profilePage]);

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

  function logout() {
    accountChanged.current = true;
    setAccount(null);
    setSavedDraftId(null);
    setStatus('');
    setQuizKey(value => value + 1);
  }

  return <>
    <header className="site-header">
      <div className="shell header-inner">
        <Brand />
        <div className="header-actions">
          {account && !profilePage && <a className="button button-outline" href="/profile">Профиль</a>}
          <button className="button button-outline" type="button" disabled={busy} onClick={() => { pendingProfile.current = null; setSignup(false); dialog.current.showModal(); }}>
            {account ? 'Аккаунт' : 'Войти'}
          </button>
        </div>
      </div>
    </header>
    {quizPage ? <Quiz key={quizKey} account={account} savedDraftId={savedDraftId} status={status} busy={busy} onInteract={() => setStatus('')} onSave={profile => {
      if (account) save(profile);
      else {
        pendingProfile.current = profile;
        setSignup(true);
        dialog.current.showModal();
      }
    }} /> : profilePage ? <Profile account={account} onRequestLogin={() => { pendingProfile.current = null; setSignup(false); dialog.current.showModal(); }} /> : policyTitle ? <Suspense fallback={<main className="shell policy-page" aria-busy="true">Загружаем документ…</main>}>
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
