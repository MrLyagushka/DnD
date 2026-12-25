import { useCallback, useEffect, useState } from 'react'
import { ApiError, api } from './api'
import Chat from './Chat'
import CreateCharacter from './CreateCharacter'
import Settings from './Settings'
import Sheet from './Sheet'
import Slots from './Slots'
import type { CharacterSheet, Rules, SlotsResponse } from './types'

type Screen = 'loading' | 'outside' | 'create' | 'slots' | 'game' | 'error'
type Tab = 'chat' | 'sheet' | 'slots' | 'settings'

function App() {
  const tg = window.Telegram?.WebApp
  const [screen, setScreen] = useState<Screen>('loading')
  const [tab, setTab] = useState<Tab>('chat')
  const [sheet, setSheet] = useState<CharacterSheet | null>(null)
  const [rules, setRules] = useState<Rules | null>(null)
  const [campaignId, setCampaignId] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [show5e, setShow5e] = useState(false)

  const openCampaign = useCallback(async (id: number | null) => {
    setCampaignId(id)
    setTab('chat')
    if (id === null) {
      setSheet(null)
      setScreen('create')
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
    Promise.all([api<CharacterSheet>('/api/character').catch((err: unknown) => {
      if (err instanceof ApiError && err.status === 404) return null
      throw err
    }), api<Rules>('/api/rules'), api<SlotsResponse>('/api/slots')])
      .then(([character, rulesData, slotsData]) => {
        setRules(rulesData)
        setSheet(character)
        setCampaignId(slotsData.slots.find((s) => s.active)?.id ?? null)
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
            <button
              type="button"
              className={`tab ${tab === 'slots' ? 'tab-active' : ''}`}
              onClick={() => setTab('slots')}
            >
              🎮 Игры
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
              <Chat key={campaignId ?? 'new'} sheet={sheet} onSheetUpdate={setSheet} />
            </div>
            {tab === 'sheet' && (
              <div className="sheet-scroll">
                <Sheet
                  sheet={sheet}
                  abilityNames={rules?.abilities ?? {}}
                  difficultyNames={rules?.difficulties ?? {}}
                  onSheetUpdate={setSheet}
                />
                <button className="btn" type="button" onClick={() => setShow5e(true)}>
                  🎲 DnD 5e
                </button>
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
        <>
          <section className="card">
            <h2 className="card-title">Дальше</h2>
            <p>Донаты уже работают: ⚙️ настройки → «💝 Поддержать проект» или /donate в боте.</p>
          </section>

          <button className="btn" type="button" onClick={() => setShow5e(true)}>
            🎲 DnD 5e
          </button>
        </>
      )}

      {show5e && (
        <div className="overlay" onClick={() => setShow5e(false)}>
          <section className="card overlay-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="card-title">🎲 DnD 5e уже в игре</h2>
            <p>
              Создай новую игру (🎮 Игры → новая) и выбери правила «DnD 5e (ядро)»: 18 навыков
              с владением, бонус мастерства, спасброски, ячейки заклинаний, короткий и длинный
              отдых, повышения характеристик на 4/8/12/16/19 уровнях.
            </p>
            <p>Старые игры продолжают жить по демо-правилам — ничего не потеряется.</p>
            <button type="button" className="btn" onClick={() => setShow5e(false)}>
              Понятно
            </button>
          </section>
        </div>
      )}
    </main>
  )
}

export default App