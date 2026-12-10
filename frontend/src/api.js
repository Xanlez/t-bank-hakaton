export async function api(path, method = 'GET', body, { signal } = {}) {
  let response;
  try {
    response = await fetch('/api' + path, {
      method,
      signal,
      headers: { 'Content-Type': 'application/json', 'X-Marshrut-Request': '1' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('Сервис недоступен. Попробуй ещё раз.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof data?.detail === 'string' ? data.detail : 'Проверь данные и попробуй ещё раз.';
    throw Object.assign(new Error(message), { status: response.status });
  }
  return data;
}
