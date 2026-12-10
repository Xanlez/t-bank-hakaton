import React from 'react';
import questions from '../../shared/questions.json';

// The exam decides which mathematics papers exist.
const hiddenSubjects = { oge: ['math_profile', 'math_base'], ege: ['math'] };
const emptyExam = { exam_type: 'ege', subject: '', score: '' };

export const examsFromApi = exams => exams.map(exam => ({ ...exam, score: String(exam.score) }));
export const examsToApi = exams => exams.map(exam => ({ ...exam, score: Number(exam.score) }));

export default function ExamFields({ exams, onChange }) {
  const change = (index, values) => onChange(exams.map((exam, position) => position === index ? { ...exam, ...values } : exam));
  return <>
    {exams.map((exam, index) => {
      const taken = exams.filter((other, position) => position !== index && other.exam_type === exam.exam_type).map(other => other.subject);
      return <div className="item-card" key={index}>
        <div className="field-grid">
          <label className="quiz-field">Экзамен
            <select value={exam.exam_type} required onChange={event => change(index, { exam_type: event.target.value, subject: '' })}>
              {Object.entries(questions.exam_types).map(([id, title]) => <option value={id} key={id}>{title}</option>)}
            </select>
          </label>
          <label className="quiz-field">Предмет
            <select value={exam.subject} required onChange={event => change(index, { subject: event.target.value })}>
              <option value="" disabled hidden>Выбери предмет</option>
              {Object.entries(questions.exam_subjects)
                .filter(([id]) => !hiddenSubjects[exam.exam_type].includes(id) && !taken.includes(id))
                .map(([id, title]) => <option value={id} key={id}>{title}</option>)}
            </select>
          </label>
          <label className="quiz-field">Балл
            <input type="number" inputMode="numeric" min="0" max="100" step="1" required value={exam.score} onChange={event => change(index, { score: event.target.value })} />
          </label>
        </div>
        <button className="text-button item-remove" type="button" onClick={() => onChange(exams.filter((_, position) => position !== index))}>Удалить</button>
      </div>;
    })}
    {exams.length < 15 && <button className="button button-outline item-add" type="button" onClick={() => onChange([...exams, emptyExam])}>Добавить экзамен</button>}
  </>;
}
