import React, { useEffect, useRef, useState } from 'react';
import questions from '../../shared/questions.json';
import Interview from './Interview.jsx';
import { api } from './api.js';

const steps = [
  ['Где ты сейчас учишься?', 'Класс или курс определяет, какие варианты можно рассматривать. Город поможет учесть очное обучение.'],
  ['Что ты можешь выделить на подготовку?', 'Укажи реальный темп и условия, которые тебе подходят.'],
  ['Какие варианты хочешь сравнить?', 'Отметь до четырёх вариантов. Если пока не определился, начни с подбора по интересам.'],
  null,
  ['Согласия', 'Ответы, маршруты и отметки хранятся 24 часа после анкеты. Чтобы сохранить их дольше, перенеси результаты в аккаунт.'],
];

function OptionGroup({ label, name, options, value, onChange, cards = false }) {
  return <fieldset className="quiz-fieldset">
    <legend>{label}</legend>
    <div className={cards ? 'answer-list comparison-grid' : 'answer-list'}>
      {options.map(option => <label className="answer" key={option.id}>
        <input type="radio" name={name} value={option.id} checked={value === option.id} onChange={() => onChange(option.id)} required />
        <span>
          {option.description ? <><strong>{option.title}</strong><small>{option.description}</small></> : option.title}
        </span>
      </label>)}
    </div>
  </fieldset>;
}

const yesNo = [{ id: 'yes', title: 'Да' }, { id: 'no', title: 'Нет' }];
const ageOptions = [{ id: 'minor', title: 'До 18 лет' }, { id: 'adult', title: '18 лет и старше' }];
const budgetOptions = [
  { id: 'free', title: 'Ищу бесплатную подготовку' },
  { id: 'limit', title: 'Готов платить за подготовку' },
];
const timeOptions = [
  { id: '1-2', title: '1–2 часа' },
  { id: '3-5', title: '3–5 часов' },
  { id: '6+', title: '6 часов или больше' },
];
const preparationOptions = [
  { id: 'start', title: 'Пока только начинаю' },
  { id: 'basics', title: 'Пробовал решать задачи или проходил курсы' },
  { id: 'experience', title: 'Уже есть проект, опыт работы или результат олимпиады' },
];

function QuizFields({ step, form, update }) {
  if (step === 0) return <>
    <div className="quiz-field">
      <label htmlFor="education">Класс или курс СПО</label>
      <select className="education-select" id="education" value={form.education ?? ''} required onChange={event => update({ education: event.target.value })}>
        <option value="" disabled hidden>Выбери класс или курс</option>
        {Object.entries(questions.education).map(([group, values]) => <optgroup label={group} key={group}>
          {Object.entries(values).map(([id, label]) => <option value={id} key={id}>{label}</option>)}
        </optgroup>)}
      </select>
    </div>
    <label className="quiz-field">Город
      <input value={form.city ?? ''} required minLength={2} maxLength={80} placeholder="Например, Казань" onChange={event => update({ city: event.target.value })} />
    </label>
  </>;

  if (step === 1) return <>
    <div className="comparison-grid paired-questions">
      <OptionGroup label="Подходит онлайн-подготовка?" name="online" options={yesNo} value={form.online} onChange={online => update({ online })} />
      <OptionGroup label="Готов переехать ради учёбы или работы?" name="relocation" options={yesNo} value={form.relocation} onChange={relocation => update({ relocation })} />
    </div>
    <OptionGroup label="Сколько часов в неделю есть на подготовку?" name="weekly-time" options={timeOptions} value={form.weeklyTime} onChange={weeklyTime => update({ weeklyTime })} />
    <OptionGroup label="Сколько можешь тратить на подготовку в месяц?" name="budget" options={budgetOptions} value={form.budgetMode} onChange={budgetMode => update({ budgetMode })} />
    {form.budgetMode === 'limit' && <label className="quiz-field">Лимит в месяц, ₽
      <input type="number" inputMode="numeric" min="1" max="10000000" step="1" value={form.budget ?? ''} required onChange={event => update({ budget: event.target.value })} />
    </label>}
  </>;

  if (step === 2) {
    const targets = form.targets ?? [];
    return <fieldset className="quiz-fieldset">
      <legend>Учёба и карьера</legend>
      <div className="answer-list">
        {questions.targets.map(option => <label className="answer" key={option.id}>
          <input type="checkbox" checked={targets.includes(option.id)} disabled={targets.length === 4 && !targets.includes(option.id)} onChange={event => {
            const next = event.target.checked ? [...targets, option.id] : targets.filter(id => id !== option.id);
            update({ targets: next, mode: next.length ? 'known' : undefined });
          }} />
          <span><strong>{option.title}</strong><small>{option.description}</small></span>
        </label>)}
        <label className="answer">
          <input type="checkbox" checked={form.mode === 'explore'} onChange={event => update({
            mode: event.target.checked ? 'explore' : undefined, targets: [],
          })} />
          <span><strong>Ещё выбираю, что мне подходит</strong><small>Подобрать варианты по моим интересам.</small></span>
        </label>
      </div>
    </fieldset>;
  }

  if (step === 3) return <>
    <OptionGroup label="Какой у тебя опыт в ИТ?" name="preparation" options={preparationOptions} value={form.preparation} onChange={preparation => update({ preparation })} />
    {form.mode === 'known' ? <label className="quiz-field">Есть срок, к которому хочешь подготовиться?
      <input type="date" value={form.deadline ?? ''} onChange={event => update({ deadline: event.target.value })} />
      <span className="field-note">Можно пропустить, если даты пока нет.</span>
    </label> : questions.interests.map(pair => <OptionGroup key={pair.id} label={pair.title} name={pair.id} options={pair.options}
      value={form.interests?.[pair.id]} onChange={choice => update({ interests: { ...form.interests, [pair.id]: choice } })} cards />)}
  </>;

  return <>
    <OptionGroup label="Возраст" name="age" options={ageOptions} value={form.age} onChange={age => update({ age, parent: false })} />
    <div className="form-policy-links">
      <a href="/privacy" target="_blank" rel="noopener">Политика обработки персональных данных</a>
      <a href="/consent" target="_blank" rel="noopener">Проект согласия на обработку данных</a>
    </div>
    <label className="answer consent-check">
      <input type="checkbox" checked={form.processing ?? false} required onChange={event => update({ processing: event.target.checked })} />
      <span>Соглашаюсь на обработку ответов для подбора маршрутов, хранение результата на 24 часа и перенос в аккаунт по моему запросу.</span>
    </label>
    {form.age === 'minor' && <label className="answer consent-check">
      <input type="checkbox" checked={form.parent ?? false} required onChange={event => update({ parent: event.target.checked })} />
      <span>Подтверждаю, что родитель или законный представитель согласен на обработку ответов.</span>
    </label>}
  </>;
}

function toQuestionnaire(form) {
  return {
    education: form.education,
    city: form.city.trim(),
    restrictions: {
      online: form.online === 'yes',
      relocation: form.relocation === 'yes',
      budget: form.budgetMode === 'free' ? 0 : Number(form.budget),
      weekly_time: form.weeklyTime,
    },
    preparation: form.preparation,
    direction: form.mode === 'known'
      ? { mode: 'known', targets: form.targets, deadline: form.deadline || null }
      : { mode: 'explore', interests: form.interests },
    consent: { age: form.age, processing: form.processing, parent: form.age === 'minor' && form.parent === true },
  };
}

function fromQuestionnaire(answers) {
  return {
    education: answers.education,
    city: answers.city,
    online: answers.restrictions.online ? 'yes' : 'no',
    relocation: answers.restrictions.relocation ? 'yes' : 'no',
    budgetMode: answers.restrictions.budget ? 'limit' : 'free',
    budget: answers.restrictions.budget || '',
    weeklyTime: answers.restrictions.weekly_time,
    preparation: answers.preparation,
    mode: answers.direction.mode,
    targets: answers.direction.targets,
    deadline: answers.direction.deadline,
    interests: answers.direction.interests,
    ...answers.consent,
  };
}

function onboardingSelection(result) {
  return {
    onboarding_id: result.onboardingId ?? null,
    progress_by_route: result.selected ? { [result.selected]: result.progress[result.selected] ?? [] } : {},
  };
}

function restorePlan(answers, plan, onboardingId = null) {
  const { routes, progress_by_route, selected_route_id, completed_steps } = plan;
  const progress = progress_by_route ?? (selected_route_id ? { [selected_route_id]: completed_steps } : {});
  const selected = routes.find(route => Object.hasOwn(progress, route.id))?.id ?? null;
  return { answers, routes, selected, progress, onboardingId };
}

function RouteTimeline({ route }) {
  const [openStep, setOpenStep] = useState(null);
  const [dismissedStep, setDismissedStep] = useState(null);
  return <ol className="route-timeline" role="list">
    {route.steps.map((item, index) => {
      const noteId = `route-${route.id}-step-${index}-note`;
      return <li className="route-milestone" key={index} data-open={openStep === index}
        data-dismissed={dismissedStep === index}
        onPointerLeave={() => { if (dismissedStep === index) setDismissedStep(null); }}>
        <button type="button" className="route-step-trigger" aria-describedby={noteId}
          onClick={() => {
            setDismissedStep(null);
            setOpenStep(openStep === index ? null : index);
          }}
          onBlur={() => { if (dismissedStep === index) setDismissedStep(null); }}
          onKeyDown={event => {
            if (event.key === 'Escape') {
              setOpenStep(null);
              setDismissedStep(index);
            }
          }}>
          <span className="route-node" aria-hidden="true">{index + 1}</span>
          <strong>{item.title}</strong>
        </button>
        <span className="route-step-note" id={noteId} role="tooltip">{item.description}</span>
        <span className="route-row-turn" aria-hidden="true"><span /></span>
      </li>;
    })}
  </ol>;
}

function RouteDetails({ route }) {
  const facts = [
    ['Формат поиска', route.format],
    ['Нагрузка', route.workload],
    ['Твой бюджет', route.cost],
    ['Что учесть', route.tradeoff],
  ].filter(([, value]) => value);
  if (!facts.length && !route.sources?.length) return null;

  return <div className="route-details">
    <h3>Условия и источники</h3>
    {facts.length > 0 && <dl className="strategy-details">
      {facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>}
    {route.sources?.length > 0 && <ul className="source-list">
      {route.sources.map(source => <li key={source.url}>
        <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
      </li>)}
    </ul>}
  </div>;
}

function StrategyCard({ route, recommended, selected, onSelect }) {
  const [expanded, setExpanded] = useState(false);
  const contentId = `route-${route.id}-content`;

  return <article className="strategy-card" data-recommended={recommended} data-selected={selected}>
    <div className="strategy-header">
      <button className="strategy-toggle" type="button" aria-expanded={expanded} aria-controls={contentId}
        onClick={() => setExpanded(!expanded)}>
        <span className="strategy-title">
          <span className="strategy-name">{route.title}</span>
          {recommended && <span className="strategy-recommendation">Рекомендуем</span>}
        </span>
        <span className="strategy-summary muted">{route.summary}</span>
      </button>
      <label className="strategy-selection">
        <input type="radio" name="route-strategy" checked={selected} onChange={onSelect}
          aria-label={`Выбрать стратегию: ${route.title}`} />
        <span>{selected ? 'Стратегия выбрана' : 'Выбрать стратегию'}</span>
      </label>
    </div>
    <div className="strategy-content" id={contentId} hidden={!expanded}>
      <RouteTimeline route={route} />
      <RouteDetails route={route} />
    </div>
  </article>;
}

function RouteResults({ result, heading, onChange, onEdit, onSave, onInteract, status, busy, guest, onInterview }) {
  return <section className="quiz-panel" aria-labelledby="result-title">
    <h1 id="result-title" ref={heading} tabIndex={-1}>Сравни маршруты</h1>
    <p className="muted">Открой стратегии, чтобы сравнить шаги и выбрать подходящий маршрут.</p>
    {guest && <p className="save-status muted">Временный план доступен 24 часа после анкеты. Сохрани результаты в аккаунте, чтобы вернуться к ним позже.</p>}
    <fieldset className="quiz-fieldset route-fieldset" disabled={busy}>
      <legend className="visually-hidden">Маршруты и шаги</legend>
      {result.routes.map((route, index) => <StrategyCard key={route.id} route={route}
        recommended={index === 0} selected={result.selected === route.id} onSelect={() => {
          onInteract();
          onChange({ ...result, selected: route.id });
        }} />)}
    </fieldset>
    <div className="quiz-actions result-actions">
      <button className="button button-outline" type="button" disabled={busy} onClick={onEdit}>Изменить ответы</button>
      <button className="button button-primary" type="button" disabled={busy || !result.selected} onClick={() => onSave(onboardingSelection(result))}>
        {busy ? 'Сохраняем…' : 'Сохранить результаты'}
      </button>
    </div>
    {status && <p className="save-status" role="status">{status}</p>}
    <button className="button button-outline" type="button" onClick={onInterview}>Пройти интервью для подбора вузов и стажировок</button>
  </section>;
}

function updatePlan(answers, routes, previous, onboardingId) {
  const route = routes.find(item => item.id === previous?.selected);
  const selected = route?.id ?? null;
  const progress = {};
  if (route) {
    const previousSteps = previous.routes.find(item => item.id === selected).steps;
    progress[selected] = (previous.progress[selected] ?? []).flatMap(index => {
      const match = route.steps.findIndex(step => step.title === previousSteps[index].title && step.description === previousSteps[index].description);
      return match === -1 ? [] : [match];
    });
  }
  return { answers, routes, selected, progress, onboardingId };
}

export default function Quiz({ account, savedDraftId, onSave, onInteract, status, busy }) {
  const [form, setForm] = useState({});
  const [step, setStep] = useState(0);
  const [result, setResult] = useState(null);
  const [interview, setInterview] = useState(false);
  const [loading, setLoading] = useState(false);
  const [restoring, setRestoring] = useState(true);
  const [draftError, setDraftError] = useState('');
  const [error, setError] = useState('');
  const heading = useRef(null);
  const touched = useRef(false);
  const shouldFocus = useRef(false);
  const previousResult = useRef(null);

  const progressWrites = useRef(Promise.resolve());

  useEffect(() => {
    let active = true;
    api('/onboarding').then(({ onboarding }) => {
      if (!active || touched.current || !onboarding) return;
      setForm(fromQuestionnaire(onboarding.answers));
      setResult(restorePlan(onboarding.answers, onboarding.plan, onboarding.id));
    }).catch(failure => {
      if (active && !touched.current) setError(failure.message);
    }).finally(() => {
      if (active) setRestoring(false);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (restoring || !account?.plan || touched.current || result?.onboardingId) return;
    setForm(fromQuestionnaire(account.answers));
    setResult(restorePlan(account.answers, account.plan));
  }, [account, restoring, result?.onboardingId]);

  function changeResult(next) {
    touched.current = true;
    setResult(next);
    setDraftError('');
    if (!next.onboardingId) return;
    const selection = onboardingSelection(next);
    const queued = progressWrites.current.then(() => api('/onboarding', 'PATCH', selection));
    progressWrites.current = queued.catch(failure => {
      if (failure.status !== 410) setDraftError('Не удалось сохранить выбор стратегии во временном плане.');
    });
  }

  useEffect(() => {
    if (!shouldFocus.current) return;
    shouldFocus.current = false;
    heading.current?.focus();
  }, [step, Boolean(result)]);

  function update(values) {
    touched.current = true;
    setForm(current => ({ ...current, ...values }));
    setError('');
  }

  async function advance(event) {
    event.preventDefault();
    touched.current = true;
    if (step === 0 && form.city.trim().length < 2) {
      setError('Укажи название города.');
      return;
    }
    if (step === 2 && form.mode !== 'explore' && !form.targets?.length) {
      setError('Отметь хотя бы один вариант или подбери варианты по интересам.');
      return;
    }
    if (step < steps.length - 1) {
      shouldFocus.current = true;
      setStep(step + 1);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const answers = toQuestionnaire(form);
      const { routes, onboarding_id } = await api('/routes', 'POST', answers);
      shouldFocus.current = true;
      const next = updatePlan(answers, routes, previousResult.current, onboarding_id);
      if (next.selected) changeResult(next);
      else setResult(next);
      setInterview(true);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }

  const [title, description] = steps[step] ?? (form.mode === 'known'
    ? ['С чего ты начинаешь?', 'Укажи опыт и дату, если уже есть дедлайн.']
    : ['Что тебе было бы интересно попробовать?', 'Расскажи о своём опыте и выбери одну карточку в каждой паре.']);

  const activeResult = result?.onboardingId === savedDraftId ? { ...result, onboardingId: null } : result;

  return <main className={result ? 'shell quiz-page results-page' : `shell quiz-page step-${step + 1}`}>
    <a className="back-link" href="/">На главную</a>
    {restoring ? <p className="muted save-status" role="status">Загружаем анкету…</p> : activeResult && interview ?
      <Interview key={activeResult.onboardingId ?? account?.email} result={activeResult} onBack={() => setInterview(false)} /> : activeResult ? <RouteResults
      onInterview={() => setInterview(true)}
      result={activeResult} heading={heading} onChange={changeResult} onSave={onSave} status={status || draftError}
      busy={busy} guest={!account} onInteract={onInteract} onEdit={() => {
      touched.current = true;
      shouldFocus.current = true;
      onInteract();
      setDraftError('');
      previousResult.current = result;
      setStep(0);
      setResult(null);
    }} /> : <section className="quiz-panel" aria-labelledby="question-title">
      <div className="progress-label">Шаг {step + 1} из {steps.length}</div>
      <progress aria-label="Прогресс анкеты" value={step + 1} max={steps.length} />
      <h1 id="question-title" tabIndex={-1} ref={heading}>{title}</h1>
      <p className="muted">{description}</p>
      <form className="quiz-form" onSubmit={advance}>
        <fieldset className="quiz-fields" disabled={loading}>
          <legend className="visually-hidden">{title}</legend>
          <QuizFields step={step} form={form} update={update} />
        </fieldset>
        {error && <p className="field-error" role="alert">{error}</p>}
        <div className="quiz-actions">
          {step > 0 && <button className="button button-outline" type="button" disabled={loading} onClick={() => {
            shouldFocus.current = true;
            setError('');
            setStep(step - 1);
          }}>Назад</button>}
          <button className="button button-primary quiz-next" type="submit" disabled={loading}>
            {loading ? 'Подбираем маршруты…' : step === steps.length - 1 ? 'Перейти к интервью' : 'Далее'}
          </button>
        </div>
      </form>
    </section>}
  </main>;
}
