import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import privacy from '../../policy_docs/политика_обработки_персональных_данных.md?raw';
import consent from '../../policy_docs/согласие_на_обработку_персональных_данных.md?raw';
import cookies from '../../policy_docs/уведомление-об-использовании-cookie.md?raw';

const documents = { '/privacy': privacy, '/consent': consent, '/cookies': cookies };
const markdownComponents = {
  table({ node: _node, ...props }) {
    return <div className="policy-table" role="region" aria-label="Таблица документа" tabIndex={0}>
      <table {...props} />
    </div>;
  },
};

export default function PolicyDocument({ path }) {
  return <main className="shell policy-page">
    <article className="policy-content">
      <aside className="policy-notice" aria-label="Статус документа">
        <strong>Проект документа для прототипа</strong>
        <p>В тексте описана планируемая версия сервиса. Реквизиты оператора и указанные функции требуют подтверждения перед запуском с реальными данными.</p>
        {path === '/cookies' && <p>В прототипе используются технические cookie <code>marshrut_session</code> для входа (до семи дней) и <code>marshrut_onboarding</code> для восстановления результата анкеты (до 24 часов).</p>}
      </aside>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents} skipHtml>
        {documents[path]}
      </ReactMarkdown>
    </article>
  </main>;
}
