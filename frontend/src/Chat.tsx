import { useCallback, useEffect, useRef, useState } from 'react'
import { api, apiBlob, apiForm, apiStream } from './api'
import { cardHaptic, haptic } from './haptics'
import type { CharacterSheet, ChatMessage, GameCard, HistoryResponse, VoiceStatus } from './types'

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
  if (card.kind === 'combat_start') {
    return (
      <div className="game-card">
        ⚔️ Бой начался{card.reason ? ` — ${card.reason}` : ''}:{' '}
        {card.enemies.map((e) => `${e.name} (${e.hp} HP)`).join(', ')}
        <div>Инициатива: {card.order.join(' → ')}</div>
      </div>
    )
  }
  if (card.kind === 'attack') {
    const label = card.critical ? 'Крит!' : card.fumble ? 'Провал!' : card.hit ? 'Попадание' : 'Промах'
    return (
      <div className="game-card">
        🗡 Атака: {card.target}
        <div>
          d20 = {card.kept} {card.modifier >= 0 ? '+' : '−'} {Math.abs(card.modifier)} = <b>{card.total}</b> vs КД{' '}
          {card.ac} <span className={card.hit ? 'status-ok' : 'status-error'}>{label}</span>
          {card.hit && card.damage !== null && (
            <> · урон {card.damage} → {card.defeated ? 'враг повержен!' : `${card.target_hp}/${card.target_max_hp} HP`}</>
          )}
        </div>
      </div>
    )
  }
  if (card.kind === 'enemy_attack') {
    return (
      <div className="game-card">
        🩸 {card.actor} атакует
        <div>
          d20 = {card.kept} {card.modifier >= 0 ? '+' : '−'} {Math.abs(card.modifier)} = <b>{card.total}</b> vs защита{' '}
          {card.ac} <span className={card.hit ? 'status-error' : 'status-ok'}>{card.hit ? 'Попадание' : 'Промах'}</span>
          {card.hit && card.damage !== null && <> · урон {card.damage}</>} → HP {card.hp}/{card.max_hp}
        </div>
      </div>
    )
  }
  if (card.kind === 'combat_end') {
    return <div className="game-card">🏁 Бой окончен{card.reason ? ` — ${card.reason}` : ''}</div>
  }
  if (card.kind === 'gm_fix') {
    return (
      <div className="game-card">
        🛠 Мастер исправил ошибку: {card.reason}. {card.changes}
      </div>
    )
  }
  if (card.kind === 'death' && card.hardcore) {
    return (
      <div className="game-card status-error">
        💀 {card.actor} погиб навсегда{card.world_over ? '. Мир окончен' : ''}
      </div>
    )
  }
  if (card.kind === 'death') {
    return (
      <div className="game-card">
        💀 Поражение — откат к началу боя · HP {card.hp}/{card.max_hp}
      </div>
    )
  }
  if (card.kind === 'xp') {
    return (
      <div className="game-card">
        ✨ +{card.amount} XP{card.reason ? ` — ${card.reason}` : ''} · уровень {card.level} ({card.xp}/{card.xp_to_next})
        {card.leveled_up && <div className="status-ok">🎉 Новый уровень! Максимум HP вырос до {card.max_hp}</div>}
        {card.pending_asi ? <div className="status-ok">📈 Доступно повышение характеристик (+2) — в листе персонажа</div> : null}
      </div>
    )
  }
  if (card.kind === 'skill_check' || card.kind === 'save') {
    const label = card.critical ? 'Критический успех!' : card.fumble ? 'Критический провал!' : card.success ? 'Успех' : 'Неудача'
    const cls = card.critical || card.success ? 'status-ok' : 'status-error'
    const title = card.kind === 'skill_check' ? `Навык: ${card.skill_name}` : `Спасбросок: ${card.ability_name}`
    return (
      <div className="game-card">
        🎲 {title}{card.proficient ? ' ✓ владение' : ''}
        {card.reason ? ` — ${card.reason}` : ''}
        <div>
          d20 = {card.kept} {card.modifier >= 0 ? '+' : '−'} {Math.abs(card.modifier)} = <b>{card.total}</b> vs DC {card.dc}{' '}
          <span className={cls}>{label}</span>
        </div>
      </div>
    )
  }
  if (card.kind === 'spell') {
    return (
      <div className="game-card">
        ✨ Заклинание: {card.name}{' '}
        {card.cantrip ? '(фокус)' : `· ячейка ${card.level} уровня, осталось ${card.slots_left}`}
      </div>
    )
  }
  if (card.kind === 'rest') {
    return card.rest === 'short' ? (
      <div className="game-card">
        🏕 Короткий отдых: +{card.healed} HP → {card.hp}/{card.max_hp} · костей хитов осталось {card.hit_dice_left}
      </div>
    ) : (
      <div className="game-card">
        🌙 Длинный отдых: HP {card.hp}/{card.max_hp}, ячейки и кости хитов восстановлены
      </div>
    )
  }
  if (card.kind === 'loot') {
    return <div className="game-card">💰 Добыча: {[card.coins, ...card.items].filter(Boolean).join(', ') || 'пусто'}</div>
  }
  if (card.kind === 'spend') {
    return (
      <div className="game-card">
        🪙 Потрачено: {card.coins}
        {card.reason ? ` — ${card.reason}` : ''}
      </div>
    )
  }
  return (
    <div className="game-card game-card-fact">
      {card.status === 'done' ? '✅' : card.status ? '🎯' : '📜'} {card.fact}
    </div>
  )
}

interface ChatProps {
  sheet: CharacterSheet | null
  onSheetUpdate: (sheet: CharacterSheet) => void
}

// iOS: возвращаем обычный режим звука после записи, иначе телефон остаётся «в звонке»
function setAudioSession(type: 'play-and-record' | 'playback') {
  const session = (navigator as Navigator & { audioSession?: { type: string } }).audioSession
  if (session) session.type = type
}

function releaseMic(stream: MediaStream | null) {
  stream?.getTracks().forEach((t) => t.stop())
  setAudioSession('playback')
}

function Chat({ sheet, onSheetUpdate }: ChatProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [loaded, setLoaded] = useState(false)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [streamText, setStreamText] = useState('')
  const [liveCards, setLiveCards] = useState<GameCard[]>([])
  const [error, setError] = useState('')
  const locked = sheet?.dead || sheet?.fallen // хардкор: писать больше нельзя
  const logRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  const jumpingRef = useRef(false)
  const [pinned, setPinned] = useState(true)
  const introStarted = useRef(false)
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null)
  const [autoVoice, setAutoVoice] = useState(() => localStorage.getItem('dnd-autovoice') === '1')
  const autoVoiceRef = useRef(autoVoice)
  const [recording, setRecording] = useState(false)
  const [sttBusy, setSttBusy] = useState(false)
  const [playingId, setPlayingId] = useState<number | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const playingRef = useRef<number | null>(null)
  const ticketRef = useRef(0) // номер актуального запроса озвучки: устаревшие не играют
  const [pending, setPending] = useState('') // отправленное, но ещё не пришедшее из истории
  const lastIdRef = useRef(0)
  const autoVoicedRef = useRef(0)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const micStreamRef = useRef<MediaStream | null>(null)
  const recTimerRef = useRef<number | null>(null)

  const stopAudio = useCallback(() => {
    ticketRef.current += 1
    audioRef.current?.pause()
    audioRef.current = null
    playingRef.current = null
    setPlayingId(null)
  }, [])

  const playMessage = useCallback(
    async (id: number, text: string) => {
      if (playingRef.current === id) {
        stopAudio()
        return
      }
      stopAudio()
      // занимаем плеер сразу, ещё на время загрузки: второй тап или выключение её отменят
      const ticket = ticketRef.current
      playingRef.current = id
      setPlayingId(id)
      try {
        const blob = await apiBlob('/api/voice/tts', { text, message_id: id })
        if (ticket !== ticketRef.current) return
        const url = URL.createObjectURL(blob)
        const audio = new Audio(url)
        // Темп — на плеере: синтез всегда на 1.0 (Yandex ломает речь при ускорении)
        const speed = Number(localStorage.getItem('dnd-tts-speed'))
        if (speed >= 0.5 && speed <= 2) audio.playbackRate = speed
        audioRef.current = audio
        audio.onended = () => {
          URL.revokeObjectURL(url)
          if (ticket === ticketRef.current) stopAudio()
        }
        await audio.play()
      } catch (err) {
        if (ticket !== ticketRef.current) return
        stopAudio()
        setError(err instanceof Error ? err.message : 'Не удалось озвучить')
      }
    },
    [stopAudio],
  )

  // автоозвучка: каждое сообщение один раз; повторный playMessage остановил бы играющее
  const autoPlay = useCallback(
    (id: number, text: string) => {
      if (autoVoicedRef.current === id || playingRef.current === id) return
      autoVoicedRef.current = id
      void playMessage(id, text)
    },
    [playMessage],
  )

  const toggleAutoVoice = () => {
    const next = !autoVoice
    setAutoVoice(next)
    autoVoiceRef.current = next
    localStorage.setItem('dnd-autovoice', next ? '1' : '0')
    if (!next) stopAudio()
  }

  const startRecording = async () => {
    if (busy || recording || sttBusy) return
    try {
      stopAudio()
      setAudioSession('play-and-record')
      // Обработка «как в звонке» выключена: она переводит телефон в режим разговора.
      // Поток закрывается сразу после записи; разрешение запоминает сам WebView.
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      })
      micStreamRef.current = stream
      const options: MediaRecorderOptions = { audioBitsPerSecond: 128_000 }
      if (MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) options.mimeType = 'audio/webm;codecs=opus'
      const rec = new MediaRecorder(stream, options)
      const startedAt = Date.now()
      chunksRef.current = []
      rec.ondataavailable = (e) => {
        if (e.data.size) chunksRef.current.push(e.data)
      }
      rec.onstop = async () => {
        releaseMic(stream)
        if (recTimerRef.current !== null) {
          clearTimeout(recTimerRef.current)
          recTimerRef.current = null
        }
        setRecording(false)
        if (Date.now() - startedAt < 700) {
          setError('Слишком короткая запись — тапни 🎤, говори, потом тапни ещё раз')
          return
        }
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || 'audio/webm' })
        if (!blob.size) return
        setSttBusy(true)
        try {
          const form = new FormData()
          form.append('file', blob, rec.mimeType.includes('mp4') ? 'voice.mp4' : 'voice.webm')
          const { text } = await apiForm<{ text: string }>('/api/voice/stt', form)
          if (text) setInput((v) => (v ? `${v} ${text}` : text))
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Не удалось распознать речь')
        } finally {
          setSttBusy(false)
        }
      }
      recorderRef.current = rec
      rec.start(250)
      setRecording(true)
      recTimerRef.current = window.setTimeout(() => stopRecording(), 60_000)
    } catch {
      releaseMic(micStreamRef.current)
      setError('Микрофон недоступен — разреши доступ к микрофону')
    }
  }

  const stopRecording = () => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }

  const toggleRecording = () => {
    if (recording) stopRecording()
    else void startRecording()
  }

  useEffect(() => {
    api<VoiceStatus>('/api/voice/status')
      .then((status) => {
        localStorage.setItem('dnd-tts-speed', String(status.speed))
        setVoiceStatus(status)
      })
      .catch(() => {})
    return () => {
      stopAudio()
      releaseMic(micStreamRef.current)
    }
  }, [stopAudio])

  const scrollToEnd = useCallback((smooth = false) => {
    const el = logRef.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }, [])

  const onLogScroll = () => {
    const el = logRef.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40
    if (jumpingRef.current) {
      if (atBottom) jumpingRef.current = false
      return
    }
    stickRef.current = atBottom
    setPinned(atBottom)
  }

  const jumpToBottom = () => {
    jumpingRef.current = true
    stickRef.current = true
    setPinned(true)
    scrollToEnd(true)
  }

  useEffect(() => {
    if (stickRef.current) scrollToEnd()
  }, [messages, pending, streamText, liveCards, scrollToEnd])

  const send = useCallback(
    async (text: string) => {
      if (!sheet) return
      setBusy(true)
      setError('')
      setStreamText('')
      setLiveCards([])
      setPending(text)
      const beforeId = lastIdRef.current
      const isSaved = (history: HistoryResponse) =>
        history.messages.some((m) => m.role === 'user' && m.id > beforeId && m.content === text)
      stickRef.current = true
      setPinned(true)
      scrollToEnd()
      let streamError = ''
      try {
        await apiStream('/api/game/turn', { text }, (event) => {
          if (event.type === 'delta') setStreamText((t) => t + event.text)
          else if (event.type === 'card') {
            cardHaptic(event.card)
            setLiveCards((c) => [...c, event.card])
          } else if (event.type === 'done') {
            // в группе смерти-карточки нет: герой просто падает с 0 HP
            if (event.character.hp <= 0 && sheet.hp > 0) haptic('death')
            onSheetUpdate(event.character)
          }
          else if (event.type === 'error') streamError = event.detail
        })
        const history = await api<HistoryResponse>('/api/game/history')
        setMessages(history.messages)
        setPending('')
        if (streamError) {
          setError(streamError)
          if (!isSaved(history)) setInput((v) => v || text) // сервер не принял ход — вернуть текст
        }
        const last = [...history.messages].reverse().find((m) => m.role === 'assistant')
        if (!streamError && autoVoiceRef.current && last) autoPlay(last.id, last.content)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Не удалось связаться с рассказчиком')
        const history = await api<HistoryResponse>('/api/game/history').catch(() => null)
        if (history) setMessages(history.messages)
        if (!history || !isSaved(history)) setInput((v) => v || text)
      } finally {
        setPending('')
        setBusy(false)
        setStreamText('')
        setLiveCards([])
        api<CharacterSheet>('/api/character')
          .then(onSheetUpdate)
          .catch(() => {})
      }
    },
    [onSheetUpdate, autoPlay, scrollToEnd, sheet],
  )

  // чужие ходы: раз в 4 с проверяем, появилось ли новое сообщение
  const lastId = messages.length ? messages[messages.length - 1].id : 0
  lastIdRef.current = lastId
  useEffect(() => {
    if (!sheet || !loaded || busy) return
    const timer = window.setInterval(() => {
      if (document.hidden) return
      api<{ id: number }>('/api/game/last')
        .then(async ({ id }) => {
          if (id === lastId) return
          const history = await api<HistoryResponse>('/api/game/history')
          setMessages(history.messages)
          // ответ на чужой ход озвучиваем так же, как на свой
          const reply = [...history.messages].reverse().find((m) => m.role === 'assistant')
          if (reply && reply.id > lastId && autoVoiceRef.current) autoPlay(reply.id, reply.content)
          onSheetUpdate(await api<CharacterSheet>('/api/character'))
        })
        .catch(() => {})
    }, 4000)
    return () => window.clearInterval(timer)
  }, [sheet, loaded, busy, lastId, onSheetUpdate, autoPlay])

  useEffect(() => {
    if (!sheet) {
      setLoaded(true)
      return
    }
    if (introStarted.current) return
    introStarted.current = true
    api<HistoryResponse>('/api/game/history')
      .then((history) => {
        setMessages(history.messages)
        setLoaded(true)
        if (history.messages.length === 0) void send('')
      })
      .catch((err: Error) => {
        setError(err.message)
        setLoaded(true)
      })
  }, [send, sheet])

  const submit = () => {
    const text = input.trim()
    if (!text || busy || !sheet || locked) return
    setInput('')
    void send(text)
  }

  return (
    <section className="card chat">
      <div className="chat-header">
        <h2 className="card-title">🕯️ Рассказчик</h2>
      </div>

      <div
        className="chat-log"
        ref={logRef}
        onScroll={onLogScroll}
        onPointerDown={() => {
          jumpingRef.current = false
        }}
      >
        {!loaded && <p>Открываем книгу приключений…</p>}
        {loaded && !sheet && (
          <p className="chat-thinking">
            Приключение ещё не началось. Создай игру во вкладке 📜 Лист или 🎮 Игры — и рассказчик откроет книгу.
          </p>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`chat-msg chat-msg-${m.role}`}>
            {m.cards.map((card, i) => (
              <CardView key={i} card={card} />
            ))}
            <p className="chat-text">{m.author ? `${m.author}: ${m.content}` : m.content}</p>
            {m.role === 'assistant' && voiceStatus?.tts_enabled && (
              <button
                type="button"
                className="voice-play"
                onClick={() => void playMessage(m.id, m.content)}
                title="Озвучить"
              >
                {playingId === m.id ? '⏹' : '▶'}
              </button>
            )}
          </div>
        ))}
        {pending && (
          <div className="chat-msg chat-msg-user">
            <p className="chat-text">{pending}</p>
          </div>
        )}
        {busy && (streamText || liveCards.length > 0) && (
          <div className="chat-msg chat-msg-assistant">
            {liveCards.map((card, i) => (
              <CardView key={i} card={card} />
            ))}
            {streamText && <p className="chat-text">{streamText}</p>}
          </div>
        )}
        {busy && !streamText && liveCards.length === 0 && <p className="chat-thinking">Рассказчик думает…</p>}
      </div>

      {!pinned && (
        <button type="button" className="btn scroll-down" onClick={jumpToBottom}>
          ↓ к последним сообщениям
        </button>
      )}

      {error && <p className="status status-error">{error}</p>}

      {locked && (
        <p className="status status-error">
          {sheet?.dead
            ? '💀 Этот мир погиб. История доступна только для чтения, удалить его можно во вкладке «Игры».'
            : '💀 Твой герой погиб. Можно только следить за отрядом.'}
        </p>
      )}

      <div className="chat-input-row">
        <textarea
          className="input chat-input"
          rows={2}
          placeholder={locked ? 'Писать больше нельзя' : sheet ? 'Что ты делаешь?' : 'Сначала создай игру'}
          value={input}
          disabled={busy || !sheet || locked}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit()
            }
          }}
        />
        <button
          type="button"
          className={`btn mic-btn${recording ? ' mic-recording' : ''}`}
          disabled={busy || sttBusy || !sheet || locked || !voiceStatus?.stt_configured}
          onClick={toggleRecording}
          onContextMenu={(e) => e.preventDefault()}
          title="Тап — запись, тап — стоп"
        >
          {sttBusy ? '…' : recording ? '🔴' : '🎤'}
        </button>
        <button className="btn chat-send" type="button" disabled={busy || !sheet || locked || !input.trim()} onClick={submit}>
          ➤
        </button>
      </div>
      <div className="chat-footer">
        <label className="voice-auto">
          <input
            type="checkbox"
            checked={autoVoice}
            onChange={toggleAutoVoice}
            disabled={!voiceStatus?.tts_enabled}
          />
          🔊 озвучивать всё
        </label>
        <p className="chat-hint">
          {voiceStatus && !voiceStatus.tts_enabled ? 'лимит озвучки исчерпан · ' : ''}
          {sheet ? `HP: ${sheet.hp}/${sheet.max_hp} · ${sheet.name}` : 'нет активной игры'}
        </p>
      </div>
    </section>
  )
}

export default Chat
