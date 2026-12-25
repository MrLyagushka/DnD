import { useEffect, useState } from 'react'

type HealthStatus = 'loading' | 'ok' | 'error'

function App() {
  const tg = window.Telegram?.WebApp
  const [status, setStatus] = useState<HealthStatus>('loading')

  useEffect(() => {
    tg?.ready()
    tg?.expand()
  }, [tg])

  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/health', { signal: controller.signal })
      .then((res) => setStatus(res.ok ? 'ok' : 'error'))
      .catch(() => {
        if (!controller.signal.aborted) setStatus('error')
      })
    return () => controller.abort()
  }, [])

  const name = tg?.initDataUnsafe.user?.first_name || 'путник'

  return (
    <main className="app">
      <h1 className="greeting">Привет, {name}!</h1>
      <p className="subtitle">Simple DnD — уютные приключения с ИИ-рассказчиком</p>

      <section className="card">
        <h2 className="card-title">Связь с бэкендом</h2>
        {status === 'loading' && <p className="status status-loading">Проверяем связь…</p>}
        {status === 'ok' && <p className="status status-ok">Рассказчик на связи</p>}
        {status === 'error' && <p className="status status-error">Бэкенд недоступен</p>}
      </section>

      <section className="card">
        <h2 className="card-title">Этап 0 — каркас</h2>
        <p>Совсем скоро здесь появится:</p>
        <ul className="soon-list">
          <li>создание твоего персонажа;</li>
          <li>приключение с ИИ-рассказчиком;</li>
          <li>голос — играй, просто говоря.</li>
        </ul>
      </section>

      <button
        className="btn"
        type="button"
        disabled
        title="Правила DnD 5e появятся на следующих этапах"
      >
        DnD 5e — скоро будет
      </button>
    </main>
  )
}

export default App