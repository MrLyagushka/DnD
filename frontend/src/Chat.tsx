import { useCallback, useEffect, useRef, useState } from 'react'
import { api, apiStream } from './api'
import type { CharacterSheet, ChatMessage, GameCard, HistoryResponse } from './types'

const MODEL_MODES: Record<string, string> = {
  standard: 'Стандарт',
  economy: 'Эконом',
  quality: 'Качество',
}

function CardView({ card }: { card: GameCard }) {
  if (card.kind === 'check') {
    const label = card.critical ? 'Критический успех!' : card.fumble ? 'Критический провал!' : card.success ? 'Успех' : 'Неудача'
    const cls = card.critical || card.success ? 'status-ok' : 'status-error'
    return (
      <div className="game-card">
        🎲 Проверка: {card.ability_name}
        {card.reason ? ` — ${card.reason}` : ''}
        <div>
          d20 = {card.kept} {card.modifier >= 0 ? '+' : '−'} {Math.abs(card.modifier)} = <b>{card.total}</b> vs DC {card.dc}{' '}
          <span className={cls}>{label}</span>
        </div>
      </div>
    )
  }
  if (card.kind === 'damage') {
    return (
      <div className="game-card">
        🎲 {card.reason || 'Бросок'}: {card.notation} = <b>{card.total}</b> [{card.rolls.join(', ')}
        {card.modifier ? ` ${card.modifier > 0 ? '+' : '−'} ${Math.abs(card.modifier)}` : ''}]
      </div>
    )
  }
  if (card.kind === 'hp') {
    return (
      <div className="game-card">
        {card.delta < 0 ? '💥 Урон' : '💚 Лечение'} {Math.abs(card.delta)}
        {card.reason ? ` — ${card.reason}` : ''} → HP {card.hp}/{card.max_hp}
      </div>
    )
  }
  if (card.kind === 'item') {
    return (
      <div className="game-card">
        🎒 {card.action === 'add' ? 'Получен предмет' : 'Предмет выбыл'}: {card.item}
      </div>
    )
  }
  return <div className="game-card game-card-fact">📜 {card.fact}</div>
}

interface ChatProps {
  sheet: CharacterSheet
  onSheetUpdate: (sheet: CharacterSheet) => void
}

function Chat({ sheet, onSheetUpdate }: ChatProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [loaded, setLoaded] = useState(false)
  const [modelMode, setModelMode] = useState('standard')
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [streamText, setStreamText] = useState('')
  const [liveCards, setLiveCards] = useState<GameCard[]>([])
  const [error, setError] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)
  const introStarted = useRef(false)

  const send = useCallback(
    async (text: string) => {
      setBusy(true)
      setError('')
      setStreamText('')
      setLiveCards([])
      let streamError = ''
      try {
        await apiStream('/api/game/turn', { text }, (event) => {
          if (event.type === 'delta') setStreamText((t) => t + event.text)
          else if (event.type === 'card') setLiveCards((c) => [...c, event.card])
          else if (event.type === 'done') onSheetUpdate(event.character)
          else if (event.type === 'error') streamError = event.detail
        })
        const history = await api<HistoryResponse>('/api/game/history')
        setMessages(history.messages)
        if (streamError) setError(streamError)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Не удалось связаться с рассказчиком')
      } finally {
        setBusy(false)
        setStreamText('')
        setLiveCards([])
      }
    },
    [onSheetUpdate],
  )

  useEffect(() => {
    if (introStarted.current) return
    introStarted.current = true
    api<HistoryResponse>('/api/game/history')
      .then((history) => {
        setMessages(history.messages)
        setModelMode(history.model_mode)
        setLoaded(true)
        if (history.messages.length === 0) void send('')
      })
      .catch((err: Error) => {
        setError(err.message)
        setLoaded(true)
      })
  }, [send])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamText, liveCards])

  const changeMode = async (mode: string) => {
    setModelMode(mode)
    try {
      await api('/api/game/settings', { method: 'PUT', body: JSON.stringify({ model_mode: mode }) })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось переключить модель')
    }
  }

  const submit = () => {
    const text = input.trim()
    if (!text || busy) return
    setInput('')
    void send(text)
  }

  return (
    <section className="card chat">
      <div className="chat-header">
        <h2 className="card-title">🕯️ Рассказчик</h2>
        <select
          className="input chat-mode"
          value={modelMode}
          disabled={busy}
          onChange={(e) => void changeMode(e.target.value)}
          title="Модель рассказчика"
        >
          {Object.entries(MODEL_MODES).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </div>

      <div className="chat-log">
        {!loaded && <p>Открываем книгу приключений…</p>}
        {messages.map((m) => (
          <div key={m.id} className={`chat-msg chat-msg-${m.role}`}>
            {m.cards.map((card, i) => (
              <CardView key={i} card={card} />
            ))}
            <p className="chat-text">{m.content}</p>
          </div>
        ))}
        {busy && (streamText || liveCards.length > 0) && (
          <div className="chat-msg chat-msg-assistant">
            {liveCards.map((card, i) => (
              <CardView key={i} card={card} />
            ))}
            {streamText && <p className="chat-text">{streamText}</p>}
          </div>
        )}
        {busy && !streamText && liveCards.length === 0 && <p className="chat-thinking">Рассказчик думает…</p>}
        <div ref={bottomRef} />
      </div>

      {error && <p className="status status-error">{error}</p>}

      <div className="chat-input-row">
        <textarea
          className="input chat-input"
          rows={2}
          placeholder="Что ты делаешь?"
          value={input}
          disabled={busy}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit()
            }
          }}
        />
        <button className="btn chat-send" type="button" disabled={busy || !input.trim()} onClick={submit}>
          ➤
        </button>
      </div>
      <p className="chat-hint">HP: {sheet.hp}/{sheet.max_hp} · {sheet.name}</p>
    </section>
  )
}

export default Chat
