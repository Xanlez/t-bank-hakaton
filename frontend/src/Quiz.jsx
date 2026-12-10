import React, { useEffect, useRef, useState } from 'react';
import questions from '../../shared/questions.json';
import { cities } from '../../shared/cities.json';
import { specialties } from '../../shared/spo_specialties.json';
import { api } from './api.js';

const isStudent = form => Boolean(form.education?.startsWith('spo_'));

// One question per step. Skills, exams and achievements are asked later in the profile, so the questionnaire stays short.
// A step with a condition is asked only when an earlier answer calls for it.
const steps = [
  { id: 'education', title: 'В каком ты классе или на каком курсе?', description: 'От этого зависит, какие варианты можно рассматривать.' },
  { id: 'specialty', title: 'На какой специальности учишься?', description: 'Специальность помогает подобрать продолжение учёбы и работу.', when: isStudent },
  { id: 'city', title: 'В каком городе ты живёшь?', description: 'Город нужен, чтобы учесть очные варианты рядом с тобой.' },
  { id: 'format', title: 'В каком формате удобно заниматься?', description: 'Покажем варианты, которые подходят по формату.' },
  { id: 'relocation', title: 'Готов переехать ради учёбы или работы?', description: 'Если да, покажем варианты и в других городах.' },
  { id: 'paid_ok', title: 'Готов платить за подготовку?', description: 'Если нет, оставим только бесплатные варианты.' },
  { id: 'weekly_time', title: 'Сколько часов в неделю есть на подготовку?', description: 'Укажи реальный темп, который получится выдерживать.' },
  { id: 'goals', title: 'К чему хочешь прийти?', description: 'Можно выбрать одну цель про учёбу и одну про работу. Если пока не знаешь, ничего не отмечай.' },
  { id: 'deadline', title: 'К какому сроку хочешь подготовиться?', description: 'От срока зависит, как распределить шаги.', when: form => form.goals?.length > 0 },
  { id: 'directions', title: 'Какие направления ИТ интересны?', description: 'Отметь до пяти. Если пока не знаешь, пропусти этот шаг: покажем варианты шире.' },
  { id: 'age_group', title: 'Сколько тебе лет?', description: 'От возраста зависят правила согласия и доступные стажировки и работа.' },
  { id: 'consent', title: 'Согласия', description: 'Ответы, маршруты и отметки хранятся 24 часа после анкеты. Чтобы сохранить их дольше, перенеси результаты в аккаунт.' },
];

function Options({ name, options, value, onChange }) {
  return <div className="answer-list">
    {options.map(option => <label className="answer" key={option.id}>
      <input type="radio" name={name} value={option.id} checked={value === option.id} onChange={() => onChange(option.id)} required />
      <span>{option.title}</span>
    </label>)}
  </div>;
}

const choices = values => Object.entries(values).map(([id, title]) => ({ id, title }));
const yesNo = [{ id: 'yes', title: 'Да' }, { id: 'no', title: 'Нет' }];
// Plain single-choice questions: the answer is stored under the step id.
const singleChoice = {
  format: choices(questions.formats),
  relocation: yesNo,
  paid_ok: yesNo,
  weekly_time: choices(questions.weekly_time),
  deadline: choices(questions.deadlines),
};

// Cities that share a name are told apart by region.
const repeatedCities = cities.map(city => city.name).filter((name, index, names) => names.indexOf(name) !== index);
const cityLabel = city => repeatedCities.includes(city.name) ? `${city.name}, ${city.region}` : city.name;
const cityCodes = Object.fromEntries(cities.map(city => [cityLabel(city).toLowerCase(), city.code]));
const cityLabels = Object.fromEntries(cities.map(city => [city.code, cityLabel(city)]));
const findCity = label => cityCodes[(label ?? '').trim().toLowerCase()];

function QuizFields({ id, title, form, update }) {
  if (id in singleChoice) return <Options name={id} options={singleChoice[id]} value={form[id]} onChange={value => update({ [id]: value })} />;

  if (id === 'education') return <div className="quiz-field"><select className="education-select" aria-label={title} value={form.education ?? ''} required onChange={event => {
    const education = event.target.value;
    // Students of colleges do not choose between colleges again.
    update({ education, goals: education.startsWith('spo_') ? (form.goals ?? []).filter(goal => goal !== 'admission_college') : form.goals });
  }}>
    <option value="" disabled hidden>Выбери класс или курс</option>
    {Object.entries(questions.education).map(([group, values]) => <optgroup label={group} key={group}>
      {Object.entries(values).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
    </optgroup>)}
  </select></div>;

  if (id === 'specialty') return <div className="quiz-field"><select aria-label={title} value={form.spo_specialty_code ?? ''} required onChange={event => update({ spo_specialty_code: event.target.value })}>
    <option value="" disabled hidden>Выбери специальность</option>
    {specialties.map(item => <option value={item.code} key={item.code}>{item.code === 'other' ? item.title : `${item.code} ${item.title}`}</option>)}
  </select></div>;

  if (id === 'city') return <>
    <div className="quiz-field">
      <input value={form.city ?? ''} list="cities" aria-label={title} required maxLength={120} placeholder="Начни вводить название" autoComplete="off" onChange={event => update({ city: event.target.value })} />
      <datalist id="cities">{cities.map(city => <option value={cityLabel(city)} key={city.code} />)}</datalist>
      <span className="field-note">Выбери город из списка. Если его нет, выбери «Другой город».</span>
    </div>
    {findCity(form.city) === 'other' && <label className="quiz-field">Название города
      <input value={form.city_name ?? ''} required minLength={2} maxLength={80} placeholder="Например, Кукмор" onChange={event => update({ city_name: event.target.value })} />
    </label>}
  </>;

  if (id === 'goals') {
    const goals = form.goals ?? [];
    return <div className="answer-list">
      {questions.goals.filter(goal => !(isStudent(form) && goal.id === 'admission_college')).map(goal => <label className="answer" key={goal.id}>
        <input type="checkbox" checked={goals.includes(goal.id)} onChange={event => {
          // A new goal replaces the other goal of its group: study or work.
          const others = goals.filter(other => questions.goals.find(item => item.id === other).group !== goal.group);
          const next = event.target.checked ? [...others, goal.id] : goals.filter(other => other !== goal.id);
          update({ goals: next, deadline: next.length ? form.deadline : undefined });
        }} />
        <span><strong>{goal.title}</strong><small>{goal.description}</small></span>
      </label>)}
    </div>;
  }

  if (id === 'directions') {
    const directions = form.directions ?? [];
    return questions.directions.map(group => <fieldset className="quiz-fieldset" key={group.title}>
      <legend>{group.title}</legend>
      <div className="answer-list comparison-grid">
        {group.options.map(option => <label className="answer" key={option.id}>
          <input type="checkbox" checked={directions.includes(option.id)} disabled={directions.length === 5 && !directions.includes(option.id)} onChange={event => update({
            directions: event.target.checked ? [...directions, option.id] : directions.filter(other => other !== option.id),
          })} />
          <span><strong>{option.title}</strong><small>{option.description}</small></span>
        </label>)}
      </div>
    </fieldset>);
  }

  if (id === 'age_group') return <>
    <Options name="age" options={choices(questions.age_groups)} value={form.age_group} onChange={age_group => update({ age_group, consent_parent: false })} />
    {form.age_group === 'under_18' && <p className="policy-notice">Для стажировок и работы могут действовать ограничения по возрасту. Мы подскажем, где это важно.</p>}
  </>;

  return <>
    <div className="form-policy-links">
      <a href="/privacy" target="_blank" rel="noopener">Политика обработки персональных данных</a>
      <a href="/consent" target="_blank" rel="noopener">Проект согласия на обработку данных</a>
    </div>
    <label className="answer consent-check">
      <input type="checkbox" checked={form.consent_processing ?? false} required onChange={event => update({ consent_processing: event.target.checked })} />
      <span>Соглашаюсь на обработку ответов для подбора маршрутов, хранение результата на 24 часа и перенос в аккаунт по моему запросу.</span>
    </label>
    {form.age_group === 'under_18' && <label className="answer consent-check">
      <input type="checkbox" checked={form.consent_parent ?? false} required onChange={event => update({ consent_parent: event.target.checked })} />
      <span>Подтверждаю, что родитель или законный представитель согласен на обработку ответов.</span>
    </label>}
  </>;
}

function toQuestionnaire(form) {
  const student = isStudent(form);
  const city_code = findCity(form.city);
  const goals = form.goals ?? [];
  return {
    education: form.education,
    spo_specialty_code: student ? form.spo_specialty_code : null,
    city_code,
    city_name: city_code === 'other' ? form.city_name.trim() : null,
    format: form.format,
    relocation: form.relocation === 'yes',
    paid_ok: form.paid_ok === 'yes',
    weekly_time: form.weekly_time,
    goals,
    deadline: goals.length ? form.deadline : null,
    directions: form.directions ?? [],
    age_group: form.age_group,
    consent_processing: form.consent_processing,
    consent_parent: form.age_group === 'under_18' && form.consent_parent === true,
  };
}

function fromQuestionnaire(answers) {
  return {
    ...answers,
    city: cityLabels[answers.city_code],
    relocation: answers.relocation ? 'yes' : 'no',
    paid_ok: answers.paid_ok ? 'yes' : 'no',
    deadline: answers.deadline ?? undefined,
  };
}

// Answers saved before the questionnaire changed have another shape and cannot fill the form.
const currentAnswers = answers => Boolean(answers?.city_code) && !('exams_passed' in answers);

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

function RouteResults({ result, heading, onChange, onEdit, onSave, onInteract, status, busy, guest }) {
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
      if (!active || touched.current || !currentAnswers(onboarding?.answers)) return;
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
    if (restoring || !account?.plan || !currentAnswers(account.answers) || touched.current || result?.onboardingId) return;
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

  // Earlier answers decide which questions are asked, so the list is rebuilt on every change.
  const asked = steps.filter(item => !item.when || item.when(form));
  const current = asked[Math.min(step, asked.length - 1)];
  const { title, description } = current;

  async function advance(event) {
    event.preventDefault();
    touched.current = true;
    if (current.id === 'city' && !findCity(form.city)) {
      setError('Выбери город из списка или «Другой город».');
      return;
    }
    if (current.id === 'city' && findCity(form.city) === 'other' && form.city_name.trim().length < 2) {
      setError('Укажи название города.');
      return;
    }
    if (step < asked.length - 1) {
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
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }


  const activeResult = result?.onboardingId === savedDraftId ? { ...result, onboardingId: null } : result;

  return <main className={result ? 'shell quiz-page results-page' : 'shell quiz-page'}>
    <a className="back-link" href="/">На главную</a>
    {restoring ? <p className="muted save-status" role="status">Загружаем анкету…</p> : activeResult ? <RouteResults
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
      <progress aria-label="Прогресс анкеты" value={step + 1} max={asked.length} />
      <h1 id="question-title" tabIndex={-1} ref={heading}>{title}</h1>
      <p className="muted">{description}</p>
      <form className="quiz-form" onSubmit={advance}>
        <fieldset className="quiz-fields" disabled={loading}>
          <legend className="visually-hidden">{title}</legend>
          <QuizFields id={current.id} title={title} form={form} update={update} />
        </fieldset>
        {error && <p className="field-error" role="alert">{error}</p>}
        <div className="quiz-actions">
          {step > 0 && <button className="button button-outline" type="button" disabled={loading} onClick={() => {
            shouldFocus.current = true;
            setError('');
            setStep(step - 1);
          }}>Назад</button>}
          <button className="button button-primary quiz-next" type="submit" disabled={loading}>
            {loading ? 'Подбираем маршруты…' : step === asked.length - 1 ? 'Показать маршруты' : 'Далее'}
          </button>
        </div>
      </form>
    </section>}
  </main>;
}
