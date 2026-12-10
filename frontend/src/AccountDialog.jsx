import React, { useState } from 'react';
import { api } from './api.js';

export default function AccountDialog({ dialogRef, account, onLogin, onLogout, signup, setSignup, pendingProfile }) {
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
      {account.role === 'admin' && <a className="button button-outline full-width auth-admin-link"
        href="/#/admin" onClick={() => dialogRef.current.close()}>Открыть админку</a>}
      <button className="text-button auth-switch" onClick={logout} disabled={busy} type="button">Выйти из аккаунта</button>
    </> : <>
      <h2 id="auth-title">{signup ? 'Создать аккаунт' : 'Вход в Т-Будущее'}</h2>
      {pendingProfile.current && <p className="muted">Войди или зарегистрируйся, чтобы сохранить план.</p>}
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
