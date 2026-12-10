import React, { useState } from 'react';
import CareerAssistant from '../CareerAssistant.jsx';
import { onboardingSelection } from './questionnaire.js';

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

export default function RouteResults({ result, heading, onChange, onEdit, onSave, onInteract, status, busy, guest, onInterview }) {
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
    {onInterview && <button className="button button-outline" type="button" onClick={onInterview}>Пройти интервью для подбора вузов и стажировок</button>}
    <CareerAssistant />
  </section>;
}
