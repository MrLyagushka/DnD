import { useEffect, useState } from 'react'
import { ApiError, api } from './api'
import Chat from './Chat'
import CreateCharacter from './CreateCharacter'
import Sheet from './Sheet'
import type { CharacterSheet, Rules } from './types'

type Screen = 'loading' | 'outside' | 'create' | 'game' | 'error'
type Tab = 'chat' | 'sheet'

function App() {
  const tg = window.Telegram?.WebApp
  const [screen, setScreen] = useState<Screen>('loading')
  const [tab, setTab] = useState<Tab>('chat')
  const [sheet, setSheet] = useState<CharacterSheet | null>(null)
  const [rules, setRules] = useState<Rules | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    tg?.ready()
    tg?.expand()
  }, [tg])

  useEffect(() => {
    if (!tg?.initData) {
      setScreen('outside')
      return
    }
    Promise.all([api<CharacterSheet>('/api/character').catch((err: unknown) => {
      if (err instanceof ApiError && err.status === 404) return null
      throw err
    }), api<Rules>('/api/rules')])
      .then(([character, rulesData]) => {
        setRules(rulesData)
        setSheet(character)
        setScreen(character ? 'game' : 'create')
      })
      .catch((err: Error) => {
        setError(err.message)
        setScreen('error')
      })
  }, [tg])

  const name = tg?.initDataUnsafe.user?.first_name || 'путник'

  return (
    <main className={`app${screen === 'game' ? ' app-game' : ''}`}>
      {screen !== 'game' && (
        <>
          <h1 className="greeting">Привет, {name}!</h1>
          <p className="subtitle">Simple DnD — уютные приключения с ИИ-рассказчиком</p>
        </>
      )}

      {screen === 'loading' && <section className="card"><p>Загружаем приключение…</p></section>}

      {screen === 'error' && (
        <section className="card">
          <p className="status status-error">{error}</p>
          <p>Попробуй открыть приложение заново через кнопку в боте.</p>
        </section>
      )}

      {screen === 'outside' && (
        <section className="card">
          <h2 className="card-title">Этап 2 — ИИ-рассказчик</h2>
          <p>Приключение с ИИ-рассказчиком уже ждёт — но для игры нужен вход через Telegram.</p>
          <p>Открой бота и нажми «⚔️ Играть».</p>
        </section>
      )}

      {screen === 'create' && (
        <CreateCharacter
          onCreated={(created) => {
            setSheet(created)
            setScreen('game')
          }}
        />
      )}

      {screen === 'game' && sheet && (
        <>
          <nav className="tabs topbar">
            <button
              type="button"
              className={`tab ${tab === 'chat' ? 'tab-active' : ''}`}
              onClick={() => setTab('chat')}
            >
              🕯️ Чат
            </button>
            <button
              type="button"
              className={`tab ${tab === 'sheet' ? 'tab-active' : ''}`}
              onClick={() => setTab('sheet')}
            >
              📜 Лист
            </button>
          </nav>
          <div className="game-body">
            {/* Чат не размонтируем при смене вкладки, иначе стрим генерации теряется */}
            <div className={`chat-pane${tab === 'chat' ? '' : ' chat-pane-hidden'}`}>
              <Chat sheet={sheet} onSheetUpdate={setSheet} />
            </div>
            {tab === 'sheet' && (
              <div className="sheet-scroll">
                <Sheet
                  sheet={sheet}
                  abilityNames={rules?.abilities ?? {}}
                  difficultyNames={rules?.difficulties ?? {}}
                />
                <button className="btn" type="button" disabled title="Правила DnD 5e появятся на следующих этапах">
                  DnD 5e — скоро будет
                </button>
              </div>
            )}
          </div>
        </>
      )}

      {screen !== 'game' && (
        <>
          <section className="card">
            <h2 className="card-title">Дальше</h2>
            <p>На следующих этапах: бой и донаты.</p>
          </section>

          <button className="btn" type="button" disabled title="Правила DnD 5e появятся на следующих этапах">
            DnD 5e — скоро будет
          </button>
        </>
      )}
    </main>
  )
}

export default App