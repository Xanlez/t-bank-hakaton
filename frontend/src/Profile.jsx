import React, { useEffect, useState } from 'react';
import questions from '../../shared/questions.json';
import { specialties } from '../../shared/spo_specialties.json';
import ExamFields, { examsFromApi, examsToApi } from './ExamFields.jsx';
import { api } from './api.js';

const educationLabels = Object.assign({}, ...Object.values(questions.education));
const goalLabels = Object.fromEntries(questions.goals.map(goal => [goal.id, goal.title]));
const directionLabels = Object.fromEntries(questions.directions.flatMap(group => group.options.map(option => [option.id, option.title])));
const baseSkills = questions.skills.filter(skill => skill.layer === 'base');
const skillLabels = Object.fromEntries(questions.skills.map(skill => [skill.id, skill.title]));
const links = [
  ['link_github', 'GitHub', 'https://github.com/'],
  ['link_codeforces', 'Codeforces', 'https://codeforces.com/'],
  ['link_stepik', 'Stepik', 'https://stepik.org/'],
  ['link_portfolio', 'Портфолио или сайт', 'https://'],
];
const emptyAchievement = { type: 'olympiad', title: '', year: '', result: '', url: '', level: '', award: '', skills: [] };
const ranked = type => type === 'olympiad' || type === 'hackathon';

const textOrNull = value => value.trim() || null;
const filled = values => Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value ?? '']));

function toForm(profile) {
  return {
    ...filled(profile.details),
    ...filled(profile.base_skills),
    achievements: profile.achievements.map(filled),
    exams: examsFromApi(profile.exams),
  };
}

function toUpdate(form, directionSkills) {
  return {
    ...form,
    display_name: textOrNull(form.display_name),
    school_profile: form.school_profile || null,
    target_institutions: form.target_institutions.map(name => name.trim()).filter(Boolean),
    ...Object.fromEntries(links.map(([name]) => [name, textOrNull(form[name])])),
    ...Object.fromEntries(baseSkills.map(skill => [`skill_${skill.id}`, form[`skill_${skill.id}`] === '' ? null : Number(form[`skill_${skill.id}`])])),
    // Only skills of the chosen directions are kept.
    direction_skills: Object.fromEntries(directionSkills.filter(skill => skill.id in form.direction_skills).map(skill => [skill.id, form.direction_skills[skill.id]])),
    achievements: form.achievements.map(item => ({
      ...item,
      title: item.title.trim(),
      year: item.year === '' ? null : Number(item.year),
      result: textOrNull(item.result),
      url: textOrNull(item.url),
      level: ranked(item.type) && item.level || null,
      award: ranked(item.type) && item.award || null,
    })),
    exams: examsToApi(form.exams),
  };
}

function Select({ label, options, value, onChange, placeholder = 'Не указано', required = false }) {
  return <label className="quiz-field">{label}
    <select value={value} required={required} onChange={event => onChange(event.target.value)}>
      <option value="" disabled={required} hidden={required}>{placeholder}</option>
      {Object.entries(options).map(([id, title]) => <option value={id} key={id}>{title}</option>)}
    </select>
  </label>;
}

function CheckList({ label, options, values, onChange, limit }) {
  return <fieldset className="quiz-fieldset">
    <legend>{label}</legend>
    <div className="option-grid">
      {Object.entries(options).map(([id, title]) => <label className="answer" key={id}>
        <input type="checkbox" checked={values.includes(id)} disabled={limit && values.length >= limit && !values.includes(id)}
          onChange={event => onChange(event.target.checked ? [...values, id] : values.filter(value => value !== id))} />
        <span>{title}</span>
      </label>)}
    </div>
  </fieldset>;
}

function Summary({ answers }) {
  if (!answers) return <>
    <p className="muted">Класс, город, цели и направления заполняются в анкете. По ним подбираются маршруты.</p>
    <a className="button button-primary item-add" href="/anketa">Пройти анкету</a>
  </>;
  const specialty = specialties.find(item => item.code === answers.spo_specialty_code);
  const rows = [
    ['Учёба', [educationLabels[answers.education], specialty && (specialty.code === 'other' ? specialty.title : `${specialty.code} ${specialty.title}`)].filter(Boolean).join(', ')],
    ['Город', answers.city_name],
    ['Формат', `${questions.formats[answers.format]}, ${answers.relocation ? 'готов к переезду' : 'без переезда'}`],
    ['Подготовка', answers.paid_ok ? 'Можно платную' : 'Только бесплатная'],
    ['Время', `${questions.weekly_time[answers.weekly_time]} в неделю`],
    ['Цели', answers.goals.map(goal => goalLabels[goal]).join(', ') || 'Пока не знаю'],
    ['Срок', questions.deadlines[answers.deadline]],
    ['Направления', answers.directions.map(direction => directionLabels[direction]).join(', ') || 'Пока не знаю'],
  ];
  return <>
    <dl className="strategy-details">
      {rows.filter(([, value]) => value).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
    </dl>
    <a className="button button-outline item-add" href="/anketa">Изменить в анкете</a>
  </>;
}

export default function Profile({ account, onRequestLogin }) {
  const [profile, setProfile] = useState(null);
  const [form, setForm] = useState(null);
  const [state, setState] = useState('loading');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);

  function show(response) {
    setProfile(response.profile);
    setForm(toForm(response.profile));
    setState('ready');
  }

  useEffect(() => {
    let active = true;
    api('/profile').then(response => {
      if (active) show(response);
    }).catch(failure => {
      if (active) setState(failure.status === 401 ? 'guest' : 'error');
    });
    return () => { active = false; };
  }, [account?.email]);

  function update(values) {
    setForm(current => ({ ...current, ...values }));
    setStatus('');
  }

  if (state !== 'ready') return <main className="shell quiz-page profile-page">
    <a className="back-link" href="/">На главную</a>
    <section className="quiz-panel" aria-labelledby="profile-title" aria-busy={state === 'loading'}>
      <h1 id="profile-title">Профиль</h1>
      {state === 'loading' && <p className="muted">Загружаем профиль…</p>}
      {state === 'error' && <p className="field-error" role="alert">Не получилось загрузить профиль. Обнови страницу и попробуй ещё раз.</p>}
      {state === 'guest' && <>
        <p className="muted">Войди в аккаунт, чтобы заполнить профиль и вернуться к нему позже.</p>
        <button className="button button-primary item-add" type="button" onClick={onRequestLogin}>Войти</button>
      </>}
    </section>
  </main>;

  const answers = profile.answers;
  const student = answers?.education.startsWith('spo_');
  const directionSkills = questions.skills.filter(skill => skill.directions.some(direction => answers?.directions.includes(direction)));
  const changeItem = (index, values) => update({
    achievements: form.achievements.map((item, position) => position === index ? { ...item, ...values } : item),
  });

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setStatus('');
    try {
      show(await api('/profile/details', 'PUT', toUpdate(form, directionSkills)));
      setStatus('Профиль сохранён.');
    } catch (failure) {
      if (failure.status === 401) setState('guest');
      setStatus(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="shell quiz-page profile-page">
    <a className="back-link" href="/">На главную</a>
    <form className="quiz-panel" onSubmit={save} aria-labelledby="profile-title">
      <h1 id="profile-title">Профиль</h1>
      <p className="muted account-email">{profile.email}</p>
      <p className="muted">Обязательна только анкета. Остальное можно заполнять постепенно: чем больше мы знаем, тем точнее подбор.</p>

      <section className="profile-section" aria-labelledby="base-title">
        <h2 id="base-title">Основное</h2>
        <Summary answers={answers} />
      </section>

      <fieldset className="profile-fields" disabled={busy}>
        <legend className="visually-hidden">Дополнительные сведения</legend>

        <section className="profile-section" aria-labelledby="about-title">
          <h2 id="about-title">О себе</h2>
          <div className="field-grid">
            <label className="quiz-field">Как к тебе обращаться
              <input value={form.display_name} maxLength={40} placeholder="Имя или ник" autoComplete="nickname" onChange={event => update({ display_name: event.target.value })} />
            </label>
            {!student && <Select label="Профиль класса" options={questions.school_profiles} value={form.school_profile} onChange={school_profile => update({ school_profile })} />}
          </div>
          <fieldset className="quiz-fieldset">
            <legend>Куда хочешь поступить</legend>
            <p className="field-note">До пяти вузов, колледжей или программ.</p>
            {form.target_institutions.map((name, index) => <div className="inline-item" key={index}>
              <label className="quiz-field"><span className="visually-hidden">Вуз, колледж или программа {index + 1}</span>
                <input value={name} required minLength={2} maxLength={120} placeholder="Например, ИТМО, прикладная информатика" onChange={event => update({
                  target_institutions: form.target_institutions.map((value, position) => position === index ? event.target.value : value),
                })} />
              </label>
              <button className="text-button" type="button" onClick={() => update({ target_institutions: form.target_institutions.filter((_, position) => position !== index) })}>Удалить</button>
            </div>)}
            {form.target_institutions.length < 5 && <button className="button button-outline item-add" type="button" onClick={() => update({ target_institutions: [...form.target_institutions, ''] })}>Добавить</button>}
          </fieldset>
        </section>

        <section className="profile-section" aria-labelledby="skills-title">
          <h2 id="skills-title">Навыки</h2>
          <CheckList label="На чём уже писал код" options={questions.programming_languages} values={form.programming_languages} onChange={programming_languages => update({ programming_languages })} />
          {answers && <fieldset className="quiz-fieldset">
            <legend>Базовые навыки</legend>
            <p className="field-note">Оцени себя честно: от этого зависит, с чего начнётся план.</p>
            {baseSkills.map(skill => <label className="level-row" key={skill.id}>{skill.title}
              <select value={form[`skill_${skill.id}`]} onChange={event => update({ [`skill_${skill.id}`]: event.target.value })}>
                <option value="">Не оценивал</option>
                {[0, 1, 2].map(level => <option value={level} key={level}>{questions.skill_levels[level]}</option>)}
              </select>
            </label>)}
          </fieldset>}
          <fieldset className="quiz-fieldset">
            <legend>Навыки выбранных направлений</legend>
            {directionSkills.length === 0 && <p className="field-note">Выбери направления в анкете, и здесь появятся их навыки.</p>}
            {directionSkills.map(skill => <label className="level-row" key={skill.id}>{skill.title}
              <select value={form.direction_skills[skill.id] ?? ''} onChange={event => {
                const { [skill.id]: removed, ...rest } = form.direction_skills;
                update({ direction_skills: event.target.value === '' ? rest : { ...rest, [skill.id]: Number(event.target.value) } });
              }}>
                <option value="">Не оценивал</option>
                {[0, 1, 2].map(level => <option value={level} key={level}>{questions.skill_levels[level]}</option>)}
              </select>
            </label>)}
          </fieldset>
        </section>

        <section className="profile-section" aria-labelledby="exams-title">
          <h2 id="exams-title">Сданные экзамены</h2>
          <p className="muted">Только уже сданные ОГЭ и ЕГЭ. Пробники и планы не нужны.</p>
          <ExamFields exams={form.exams} onChange={exams => update({ exams })} />
        </section>

        <section className="profile-section" aria-labelledby="achievements-title">
          <h2 id="achievements-title">Достижения</h2>
          <p className="muted">Олимпиады, курсы, сертификаты и хакатоны. Ссылка на подтверждение повышает доверие к оценке навыка.</p>
          {form.achievements.map((item, index) => <div className="item-card" key={index}>
            <div className="field-grid">
              <Select label="Тип" options={questions.achievement_types} value={item.type} required onChange={type => changeItem(index, { type })} />
              <label className="quiz-field wide-field">Название
                <input value={item.title} required minLength={2} maxLength={120} onChange={event => changeItem(index, { title: event.target.value })} />
              </label>
              {ranked(item.type) && <>
                <Select label="Уровень" options={questions.achievement_levels} value={item.level} onChange={level => changeItem(index, { level })} />
                <Select label="Итог участия" options={questions.awards} value={item.award} onChange={award => changeItem(index, { award })} />
              </>}
              <label className="quiz-field">Год
                <input type="number" inputMode="numeric" min="2010" max="2100" step="1" value={item.year} onChange={event => changeItem(index, { year: event.target.value })} />
              </label>
              <label className="quiz-field">Результат
                <input value={item.result} maxLength={120} placeholder="Например, 3-е место" onChange={event => changeItem(index, { result: event.target.value })} />
              </label>
              <label className="quiz-field wide-field">Ссылка на подтверждение
                <input type="url" value={item.url} maxLength={300} placeholder="https://" onChange={event => changeItem(index, { url: event.target.value })} />
              </label>
            </div>
            <CheckList label="Какие навыки подтверждает (до трёх)" options={skillLabels} values={item.skills} limit={3} onChange={skills => changeItem(index, { skills })} />
            <button className="text-button item-remove" type="button" onClick={() => update({ achievements: form.achievements.filter((_, position) => position !== index) })}>Удалить</button>
          </div>)}
          {form.achievements.length < 30 && <button className="button button-outline item-add" type="button" onClick={() => update({ achievements: [...form.achievements, emptyAchievement] })}>Добавить достижение</button>}
        </section>

        <section className="profile-section" aria-labelledby="links-title">
          <h2 id="links-title">Ссылки</h2>
          <div className="field-grid">
            {links.map(([name, title, placeholder]) => <label className="quiz-field" key={name}>{title}
              <input type="url" value={form[name]} maxLength={300} placeholder={placeholder} onChange={event => update({ [name]: event.target.value })} />
            </label>)}
          </div>
        </section>
      </fieldset>

      {profile.skill_nodes.length > 0 && <section className="profile-section" aria-labelledby="nodes-title">
        <h2 id="nodes-title">Карта навыков</h2>
        <p className="muted">Уровень берётся из самого надёжного источника. Это не оценка шансов, а то, что уже известно о твоей подготовке. Карта обновляется после сохранения.</p>
        <dl className="strategy-details">
          {profile.skill_nodes.map(node => <div key={node.skill}>
            <dt>{skillLabels[node.skill]}</dt>
            <dd>{questions.skill_levels[node.level]}. Уверенность {questions.confidence[node.confidence]}: {node.sources.map(source => questions.skill_sources[source]).join(', ')}.</dd>
          </div>)}
        </dl>
      </section>}

      <div className="quiz-actions">
        <button className="button button-primary quiz-next" type="submit" disabled={busy}>{busy ? 'Сохраняем…' : 'Сохранить профиль'}</button>
      </div>
      {status && <p className="save-status" role="status">{status}</p>}
    </form>
  </main>;
}
