import { useCallback, useEffect, useState } from 'react'
import { ApiError, api } from './api'
import Chat from './Chat'
import CreateCharacter from './CreateCharacter'
import Npcs from './Npcs'
import Quests from './Quests'
import Settings from './Settings'
import Sheet from './Sheet'
import Slots from './Slots'
import type { CharacterSheet, Rules, SlotsResponse } from './types'

type Screen = 'loading' | 'outside' | 'create' | 'slots' | 'game' | 'error'
type Tab = 'chat' | 'sheet' | 'quests' | 'slots' | 'settings'

function App() {
  const tg = window.Telegram?.WebApp
  const [screen, setScreen] = useState<Screen>('loading')
  const [tab, setTab] = useState<Tab>('chat')
  const [sheet, setSheet] = useState<CharacterSheet | null>(null)
  const [rules, setRules] = useState<Rules | null>(null)
  const [campaignId, setCampaignId] = useState<number | null>(null)
  const [error, setError] = useState('')

  const openCampaign = useCallback(async (id: number | null) => {
    setCampaignId(id)
    setTab('chat')
    if (id === null) {
      setSheet(null)
      setScreen('game')
      return
    }
    try {
      const character = await api<CharacterSheet>('/api/character')
      setSheet(character)
      setScreen('game')
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setSheet(null)
        setScreen('create')
      } else {
        setError(err instanceof Error ? err.message : 'Не удалось открыть игру')
        setScreen('error')
      }
    }
  }, [])

  useEffect(() => {
    tg?.ready()
    tg?.expand()
  }, [tg])

  useEffect(() => {
    if (!tg?.initData) {
      setScreen('outside')
      return
    }
    const code = new URLSearchParams(window.location.search).get('join')
    const joined = code
      ? api(`/api/join/${encodeURIComponent(code)}`, { method: 'POST' }).then(() =>
          window.history.replaceState(null, '', window.location.pathname + window.location.hash))
      : Promise.resolve()
    joined
      .then(() => Promise.all([api<CharacterSheet>('/api/character').catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) return null
        throw err
      }), api<Rules>('/api/rules'), api<SlotsResponse>('/api/slots')]))
      .then(([character, rulesData, slotsData]) => {
        setRules(rulesData)
        setSheet(character)
        setCampaignId(slotsData.slots.find((s) => s.active)?.id ?? null)
        setScreen(code && !character ? 'create' : 'game')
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
        <>
          <CreateCharacter
            onCreated={(created) => {
              setSheet(created)
              setScreen('game')
              api<SlotsResponse>('/api/slots')
                .then((data) => setCampaignId(data.slots.find((s) => s.active)?.id ?? null))
                .catch(() => {})
            }}
          />
          <button type="button" className="btn" onClick={() => setScreen('slots')}>
            🎮 К списку игр
          </button>
        </>
      )}

      {screen === 'slots' && <Slots onOpen={(id) => void openCampaign(id)} />}

      {screen === 'game' && (
        <>
          <nav className="tabs topbar">
            <button
              type="button"
              className={`tab ${tab === 'chat' ? 'tab-active' : ''}`}
              onClick={() => setTab('chat')}
            >
              <span>🕯️</span>
              <span>Чат</span>
            </button>
            <button
              type="button"
              className={`tab ${tab === 'sheet' ? 'tab-active' : ''}`}
              onClick={() => setTab('sheet')}
            >
              <span>📜</span>
              <span>Лист</span>
            </button>
            <button
              type="button"
              className={`tab ${tab === 'quests' ? 'tab-active' : ''}`}
              onClick={() => setTab('quests')}
            >
              <span>🎯</span>
              <span>Цели</span>
            </button>
            <button
              type="button"
              className={`tab ${tab === 'slots' ? 'tab-active' : ''}`}
              onClick={() => setTab('slots')}
            >
              <span>🎮</span>
              <span>Игры</span>
            </button>
            <button
              type="button"
              className={`tab ${tab === 'settings' ? 'tab-active' : ''}`}
              onClick={() => setTab('settings')}
              title="Настройки озвучки"
            >
              ⚙️
            </button>
          </nav>
          <div className="game-body">
            {/* Чат не размонтируем при смене вкладки, иначе стрим генерации теряется;
                key=campaignId пересоздаёт чат при переключении игры */}
            <div className={`chat-pane${tab === 'chat' ? '' : ' chat-pane-hidden'}`}>
              <Chat
                key={`${campaignId ?? 'new'}:${sheet?.id ?? 'none'}`}
                sheet={sheet}
                onSheetUpdate={setSheet}
              />
            </div>
            {tab === 'sheet' && (
              <div className="sheet-scroll">
                {sheet ? (
                  <>
                    <Sheet
                      sheet={sheet}
                      abilityNames={rules?.abilities ?? {}}
                      difficultyNames={rules?.difficulties ?? {}}
                      onSheetUpdate={setSheet}
                    />
                    <Npcs sheet={sheet} abilityNames={rules?.abilities ?? {}} />
                  </>
                ) : (
                  <section className="card">
                    <h2 className="card-title">📜 Лист персонажа</h2>
                    <p>Создай игру — и здесь появится лист твоего героя.</p>
                    <button className="btn" type="button" onClick={() => setScreen('create')}>
                      ＋ Создать игру
                    </button>
                  </section>
                )}
              </div>
            )}
            {tab === 'quests' && (
              <div className="sheet-scroll">
                <Quests sheet={sheet} />
              </div>
            )}
            {tab === 'slots' && (
              <div className="sheet-scroll">
                <Slots onOpen={(id) => void openCampaign(id)} />
              </div>
            )}
            {tab === 'settings' && (
              <div className="sheet-scroll">
                <Settings />
              </div>
            )}
          </div>
        </>
      )}

      {screen !== 'game' && (
        <section className="card">
          <h2 className="card-title">Дальше</h2>
          <p>Донаты уже работают: ⚙️ настройки → «💝 Поддержать проект» или /donate в боте.</p>
        </section>
      )}
    </main>
  )
}

export default App