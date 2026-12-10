import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { api } from './api';

export default function CareerAssistant({ standalone = false }) {
  const Heading = standalone ? 'h1' : 'h2';
  const [question, setQuestion] = useState('');
  const [history, setHistory] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function ask(event) {
    event.preventDefault();
    const text = question.trim();
    if (!text || loading) return;
    setLoading(true);
    setError('');
    try {
      const response = await api('/assistant/ask', 'POST', { question: text, history: history.slice(-8) });
      setHistory(current => [...current, { question: text, reply: response.message }]);
      setQuestion('');
    } catch (failure) {
      setError(failure.message);
    } finally {
      setLoading(false);
    }
  }

  return <section className="route-plan" aria-labelledby="assistant-title">
    <Heading id="assistant-title">Помощник по вузам и стажировкам</Heading>
    <div role="log" aria-label="Диалог с помощником">
      {history.map((turn, index) => <article key={index} className="planned-route">
        <p><strong>Ты:</strong> {turn.question}</p>
        <ReactMarkdown disallowedElements={['img']}>{turn.reply}</ReactMarkdown>
      </article>)}
    </div>
    <form className="quiz-form" onSubmit={ask}>
      <label className="quiz-field">
        Что хочешь узнать?
        <input value={question} placeholder="Например, как подготовиться к стажировке?"
          required maxLength={2000} disabled={loading} onChange={event => setQuestion(event.target.value)} />
      </label>
      <div className="quiz-actions">
        <button className="button button-outline" disabled={loading || !question.trim()}>
          {loading ? 'Отвечаем…' : 'Спросить'}
        </button>
      </div>
    </form>
    {error && <p className="field-error" role="alert">{error}</p>}
  </section>;
}
