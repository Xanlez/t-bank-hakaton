import React, { useEffect, useRef, useState } from 'react';
import questions from '../../shared/questions.json';
import { api } from './api.js';

const directionTitles = Object.fromEntries(
  questions.directions.flatMap(group => group.options.map(option => [option.id, option.title]))
);

function sourceUrl(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

export default function Interview({ result, onBack }) {
  const answers = result.answers ?? {};
  const goals = answers.goals ?? answers.direction?.targets ?? [];
  const wantsPractice = goals.some(target => target === 'practice' || target === 'job');
  const wantsAdmission = goals.some(target => target === 'admission' || target === 'admission_university' || target === 'admission_college');
  const initialFocus = answers.direction?.text ?? (answers.directions ?? []).map(id => directionTitles[id] ?? id).join(', ');
  const [kind, setKind] = useState(wantsPractice && !wantsAdmission ? 'internship' : 'university');
  const university = kind === 'university';
  const [stage, setStage] = useState('focus');
  const [focus, setFocus] = useState(initialFocus);
  const [question, setQuestion] = useState('');
  const [detail, setDetail] = useState('');
  const [preference, setPreference] = useState('any');
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const heading = useRef(null);

  useEffect(() => { heading.current?.focus(); }, [stage]);

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (stage === 'detail') {
      setStage('ready');
      return;
    }
    setBusy(true);
    setError('');
    const payload = { onboarding_id: result.onboardingId ?? null, kind, focus: focus.trim() };
    try {
      if (stage === 'focus') {
        const response = await api('/interview/question', 'POST', payload);
        setQuestion(response.question);
        setStage('detail');
      } else {
        const response = await api('/interview/recommendations', 'POST', { ...payload, detail: detail.trim(), preference });
        setItems(response.items);
        setStage('results');
      }
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="quiz-panel interview-panel" aria-labelledby="interview-heading">
    <button className="text-button" type="button" disabled={busy} onClick={onBack}>К моим маршрутам</button>
    <h1 id="interview-heading" ref={heading} tabIndex={-1}>
      {stage === 'results' ? (university ? 'Подходящие вузы' : 'Подходящие стажировки') :
        stage === 'ready' ? 'Интервью завершено' : 'Короткое ИИ-интервью'}
    </h1>
    {stage === 'results' ? <>
      <p className="muted">{items.length ? 'Подборка по твоим ответам и условиям анкеты.' :
        'В каталоге пока нет совпадений по твоим ответам и условиям анкеты.'}</p>
      <ul className="recommendation-list">
        {items.map(item => <li key={item.organization + item.title + item.url}>
          <h2>{university ? item.organization : item.title}</h2>
          <strong>{university ? item.title : item.organization}</strong>
          <p>{university ? [item.city, item.study_form, item.budget_seats != null && `Бюджетных мест: ${item.budget_seats}`].filter(Boolean).join(' · ') : item.excerpt}</p>
          {sourceUrl(item.url) && <a href={sourceUrl(item.url)} target="_blank" rel="noopener noreferrer">
            {university ? 'Условия поступления' : 'Условия и статус набора'} ↗
          </a>}
        </li>)}
      </ul>
      <button className="button button-outline" onClick={() => setStage('focus')}>Уточнить подбор</button>
    </> : <form className="quiz-form" onSubmit={submit}>
      {stage === 'focus' && <>
        <p className="muted">Два вопроса помогут подобрать программу или стажировку с учётом твоих интересов.</p>
        <label className="quiz-field">Что подобрать?
          <select value={kind} disabled={busy} onChange={event => { setKind(event.target.value); setDetail(''); setPreference('any'); }}>
            <option value="university">Обучение в вузе</option><option value="internship">Стажировку</option>
          </select>
        </label>
        <label className="quiz-field">{initialFocus
          ? 'Тема из твоей анкеты. При желании уточни специализацию.'
          : 'Какая тема тебе особенно интересна?'}
          <input required maxLength={400} value={focus} disabled={busy} onChange={event => { setFocus(event.target.value); setDetail(''); }}
            placeholder="Например, анализ данных или разработка игр" />
        </label>
      </>}
      {stage === 'detail' && <>
        <p className="muted">Вопрос 2 из 2 · {focus}</p>
        <label className="quiz-field">{question}
          <input required value={detail} maxLength={400} onChange={event => setDetail(event.target.value)} />
        </label>
        <label className="quiz-field">{university ? 'Места для поступления' : 'Формат стажировки'}
          <select value={preference} onChange={event => setPreference(event.target.value)}>
            <option value="any">{university ? 'Бюджетные и платные' : 'Любой подходящий формат'}</option>
            {university ? <option value="budget">Только бюджетные</option> : <option value="remote">Только удалённо</option>}
          </select>
        </label>
      </>}
      {stage === 'ready' && <p>Посмотри, какие {university ? 'вузы и программы' : 'стажировки'} есть в каталоге по теме «{focus}».</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="quiz-actions">
        {stage !== 'focus' && <button className="button button-outline" type="button" disabled={busy} onClick={() => {
          setError(''); setStage(stage === 'ready' ? 'detail' : 'focus');
        }}>Назад</button>}
        <button className="button button-primary" disabled={busy || !focus.trim() || (stage === 'detail' && !detail.trim())}>
          {busy ? (stage === 'focus' ? 'Готовим вопрос…' : 'Подбираем варианты…') :
            stage === 'focus' ? 'Продолжить интервью' : stage === 'detail' ? 'Завершить интервью' :
            university ? 'Посмотреть список вузов' : 'Посмотреть стажировки'}
        </button>
      </div>
    </form>}
  </section>;
}
