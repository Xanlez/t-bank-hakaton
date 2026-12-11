import React, { useEffect, useRef, useState } from 'react';
import questions from '../../shared/questions.json';
import { api } from './api.js';

const directionTitles = Object.fromEntries(
  questions.directions.flatMap(group => group.options.map(option => [option.id, option.title]))
);

const STRENGTH_OPTIONS = [
  'Математика и логика',
  'Программирование',
  'Алгоритмы и олимпиадные задачи',
  'Работа с данными',
  'Пет-проекты и хакатоны',
  'Английский язык',
  'Командная работа',
];

export default function Interview({ result, mandatory = false, onComplete, onEditQuiz }) {
  const answers = result.answers ?? {};
  const goals = answers.goals ?? answers.direction?.targets ?? [];
  const wantsPractice = goals.some(target => target === 'practice' || target === 'job');
  const wantsAdmission = goals.some(target => target === 'admission' || target === 'admission_university' || target === 'admission_college');
  const defaultTargets = (wantsAdmission && wantsPractice)
    ? ['university', 'internship']
    : (wantsPractice && !wantsAdmission ? ['internship'] : ['university']);

  const initialFocus = answers.direction?.text ?? (answers.directions ?? []).map(id => directionTitles[id] ?? id).join(', ');
  const [selectedKinds, setSelectedKinds] = useState(defaultTargets);
  const wantUniversity = selectedKinds.includes('university');
  const wantInternship = selectedKinds.includes('internship');
  const kind = wantUniversity && wantInternship ? 'both' : (wantInternship ? 'internship' : 'university');

  const [stage, setStage] = useState('focus');
  const [focus, setFocus] = useState(initialFocus);
  const [question, setQuestion] = useState('');
  const [qaHistory, setQaHistory] = useState([]);
  const [strengths, setStrengths] = useState([]);
  const [detail, setDetail] = useState('');
  const [universityPref, setUniversityPref] = useState('any');
  const [internshipPref, setInternshipPref] = useState('any');
  const [busy, setBusy] = useState(false);
  const [loadingMode, setLoadingMode] = useState(null);
  const [error, setError] = useState('');
  const heading = useRef(null);

  useEffect(() => { heading.current?.focus(); }, [stage, question]);

  function toggleKind(target) {
    setSelectedKinds(current => {
      const exists = current.includes(target);
      if (exists && current.length === 1) return current;
      return exists ? current.filter(item => item !== target) : [...current, target];
    });
  }

  function toggleStrength(item) {
    setStrengths(current => (
      current.includes(item) ? current.filter(x => x !== item) : [...current, item]
    ));
  }

  async function finishInterview(finalHistory) {
    setLoadingMode('summary');
    const combinedDetail = finalHistory.map(turn => turn.answer).join('; ').slice(0, 400);
    const singlePref = kind === 'university' ? universityPref : (kind === 'internship' ? internshipPref : 'any');
    const completed = {
      onboarding_id: result.onboardingId ?? null,
      kind,
      focus: focus.trim(),
      detail: combinedDetail || focus.trim(),
      preference: singlePref,
      university_preference: universityPref,
      internship_preference: internshipPref,
    };
    const resp = await api('/interview/complete', 'POST', { ...completed, strengths, history: finalHistory });
    onComplete(resp?.routes);
  }

  async function submit(event) {
    event.preventDefault();
    if (busy || !selectedKinds.length) return;
    setBusy(true);
    setError('');
    const basePayload = {
      onboarding_id: result.onboardingId ?? null,
      kind,
      focus: focus.trim(),
      strengths,
    };
    if (stage === 'focus') {
      setQaHistory([]);
      setQuestion('');
      setDetail('');
      setLoadingMode('question');
      setStage('detail');
      try {
        const response = await api('/interview/question', 'POST', { ...basePayload, history: [] });
        setQuestion(response.question ?? '');
      } catch (failure) {
        setStage('focus');
        setError(failure.message);
      } finally {
        setLoadingMode(null);
        setBusy(false);
      }
      return;
    }

    if (stage === 'detail') {
      const previousHistory = qaHistory;
      const previousQuestion = question;
      const submittedAnswer = detail.trim();
      const nextHistory = [...qaHistory, { question, answer: submittedAnswer }];
      setQaHistory(nextHistory);
      setQuestion('');
      setDetail('');
      try {
        if (nextHistory.length >= 4) {
          await finishInterview(nextHistory);
        } else {
          setLoadingMode('question');
          const response = await api('/interview/question', 'POST', { ...basePayload, history: nextHistory });
          if (response.done || !response.question) {
            await finishInterview(nextHistory);
          } else {
            setQuestion(response.question);
          }
        }
      } catch (failure) {
        setQaHistory(previousHistory);
        setQuestion(previousQuestion);
        setDetail(submittedAnswer);
        setError(failure.message);
      } finally {
        setLoadingMode(null);
        setBusy(false);
      }
    }
  }

  const currentQuestionNumber = Math.min(qaHistory.length + 2, 5);
  const progressValue = stage === 'focus' ? 1 : currentQuestionNumber;
  const targetLabel = kind === 'both' ? 'вузы и стажировки' : (wantUniversity ? 'вузы' : 'стажировки');

  return <section className="quiz-panel interview-panel" aria-labelledby="interview-heading">
    <progress aria-label="Прогресс собеседования" value={progressValue} max={5} />

    <h1 id="interview-heading" ref={heading} tabIndex={-1}>Короткое ИИ-собеседование</h1>

    <form className="quiz-form" onSubmit={submit}>
      {stage === 'focus' && <>
        <p className="muted">Ответь на несколько коротких вопросов ИИ-собеседования — мы учтём твои сильные стороны, подберём {targetLabel} и сразу откроем сравнение маршрутов.</p>

        <fieldset className="quiz-fieldset">
          <legend>Что подобрать? (можно выбрать оба варианта для сравнения)</legend>
          <div className="answer-list comparison-grid">
            <label className="answer">
              <input type="checkbox" checked={wantUniversity}
                disabled={busy} onChange={() => toggleKind('university')} />
              <span><strong>Обучение в вузе</strong><small>Программы, ЕГЭ и бюджетные места</small></span>
            </label>
            <label className="answer">
              <input type="checkbox" checked={wantInternship}
                disabled={busy} onChange={() => toggleKind('internship')} />
              <span><strong>Стажировку</strong><small>Первый опыт в ИТ-компаниях</small></span>
            </label>
          </div>
        </fieldset>

        <label className="quiz-field">{initialFocus
          ? 'Тема из твоей анкеты (можно уточнить)'
          : 'Какая тема тебе особенно интересна?'}
          <input required maxLength={400} value={focus} disabled={busy} onChange={event => { setFocus(event.target.value); setDetail(''); }}
            placeholder="Например, анализ данных или разработка игр" />
        </label>

        {wantUniversity && <fieldset className="quiz-fieldset">
          <legend>Места для поступления</legend>
          <div className="answer-list comparison-grid">
            <label className="answer">
              <input type="radio" name="interview-uni-pref" value="any" checked={universityPref === 'any'}
                disabled={busy} onChange={() => setUniversityPref('any')} />
              <span><strong>Бюджетные и платные</strong></span>
            </label>
            <label className="answer">
              <input type="radio" name="interview-uni-pref" value="budget" checked={universityPref === 'budget'}
                disabled={busy} onChange={() => setUniversityPref('budget')} />
              <span><strong>Только бюджетные</strong></span>
            </label>
          </div>
        </fieldset>}

        {wantInternship && <fieldset className="quiz-fieldset">
          <legend>Формат стажировки</legend>
          <div className="answer-list comparison-grid">
            <label className="answer">
              <input type="radio" name="interview-intern-pref" value="any" checked={internshipPref === 'any'}
                disabled={busy} onChange={() => setInternshipPref('any')} />
              <span><strong>Любой формат</strong></span>
            </label>
            <label className="answer">
              <input type="radio" name="interview-intern-pref" value="remote" checked={internshipPref === 'remote'}
                disabled={busy} onChange={() => setInternshipPref('remote')} />
              <span><strong>Только удалённо</strong></span>
            </label>
          </div>
        </fieldset>}
      </>}
      {stage === 'detail' && <>
        <p className="muted">
          {loadingMode === 'summary'
            ? `Подбираем маршруты по твоим ответам · ${focus}`
            : `Вопрос ${currentQuestionNumber} из 5 · ${focus}`}
        </p>
        {qaHistory.length === 0 && <fieldset className="quiz-fieldset" disabled={busy}>
          <legend>Что у тебя уже получается лучше всего? (можно выбрать несколько)</legend>
          <div className="strength-chips">
            {STRENGTH_OPTIONS.map(option => (
              <button
                key={option}
                type="button"
                className="strength-chip"
                disabled={busy}
                aria-pressed={strengths.includes(option)}
                onClick={() => toggleStrength(option)}
              >
                {option}
              </button>
            ))}
          </div>
        </fieldset>}
        <div className="quiz-field">
          {loadingMode || !question ? (
            <div className="question-skeleton" role="status" aria-live="polite"
              aria-label={loadingMode === 'summary' ? 'Готовим маршруты…' : 'Генерируем вопрос…'}>
              <span className="question-skeleton-bar" />
              <span className="question-skeleton-bar question-skeleton-bar-short" />
            </div>
          ) : (
            <label className="question-label" htmlFor="interview-answer">{question}</label>
          )}
          <input id="interview-answer" required value={detail} maxLength={400}
            disabled={busy || Boolean(loadingMode) || !question}
            placeholder={loadingMode === 'summary' ? 'Открываем сравнение маршрутов…' : loadingMode ? 'Формулируем следующий вопрос…' : 'Напиши кратко своими словами'}
            onChange={event => setDetail(event.target.value)} />
        </div>
      </>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="quiz-actions">
        {stage === 'focus' ? (
          mandatory ? (
            onEditQuiz && <button className="button button-outline" type="button" disabled={busy} onClick={onEditQuiz}>Назад к анкете</button>
          ) : (
            <button className="button button-outline" type="button" disabled={busy} onClick={() => onComplete()}>Назад к маршрутам</button>
          )
        ) : (
          <button className="button button-outline" type="button" disabled={busy} onClick={() => {
            setError('');
            setStage('focus');
          }}>Назад</button>
        )}
        <button className="button button-primary" disabled={busy || !selectedKinds.length || !focus.trim() || (stage === 'detail' && (!question || !detail.trim()))}>
          {loadingMode === 'summary' ? 'Готовим маршруты…' : loadingMode === 'question' ? 'Генерируем вопрос…' : stage === 'focus' ? 'Начать собеседование' : 'Продолжить'}
        </button>
      </div>
    </form>
  </section>;
}
