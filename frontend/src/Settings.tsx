import { useEffect, useRef, useState } from 'react'
import { api, apiBlob } from './api'
import Donate from './Donate'
import Usage from './Usage'
import type { UserSettings } from './types'

const VOICE_LABELS: Record<string, string> = {
  alena: 'Алёна (женский)',
  filipp: 'Филипп (мужской)',
  ermil: 'Ермил (мужской)',
  jane: 'Джейн (женский)',
  oksana: 'Оксана (женский)',
  zahar: 'Захар (мужской)',
}

const PREVIEW_TEXT = 'Привет, путник. Так звучит твой рассказчик в этой кампании.'

function Settings() {
  const [settings, setSettings] = useState<UserSettings | null>(null)
  const [error, setError] = useState('')
  const [previewing, setPreviewing] = useState(false)
  const [showDonate, setShowDonate] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    api<UserSettings>('/api/settings')
      .then((data) => {
        localStorage.setItem('dnd-tts-speed', String(data.tts_speed))
        setSettings(data)
      })
      .catch((err: Error) => setError(err.message))
    return () => {
      audioRef.current?.pause()
      audioRef.current = null
    }
  }, [])

  const save = async (next: UserSettings) => {
    setSettings(next)
    localStorage.setItem('dnd-tts-speed', String(next.tts_speed))
    setError('')
    try {
      await api('/api/settings', {
        method: 'PUT',
        body: JSON.stringify({ tts_voice: next.tts_voice, tts_speed: next.tts_speed }),
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сохранить настройки')
    }
  }

  const preview = async () => {
    if (!settings || previewing) return
    setPreviewing(true)
    setError('')
    try {
      const blob = await apiBlob('/api/voice/tts', { text: PREVIEW_TEXT })
      const url = URL.createObjectURL(blob)
      const audio = new Audio(url)
      audio.playbackRate = settings.tts_speed
      audioRef.current = audio
      audio.onended = () => {
        URL.revokeObjectURL(url)
        setPreviewing(false)
      }
      await audio.play()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось озвучить пример')
      setPreviewing(false)
    }
  }

  if (showDonate) {
    return <Donate onBack={() => setShowDonate(false)} />
  }

  if (!settings) {
    return <section className="card">{error ? <p className="status status-error">{error}</p> : <p>Загружаем настройки…</p>}</section>
  }

  return (
    <>
    <section className="card">
      <h2 className="card-title">⚙️ Настройки озвучки</h2>

      <label className="field">
        <span className="field-label">Голос рассказчика</span>
        <select
          className="input"
          value={settings.tts_voice}
          onChange={(e) => void save({ ...settings, tts_voice: e.target.value })}
        >
          {settings.voices.map((voice) => (
            <option key={voice} value={voice}>{VOICE_LABELS[voice] ?? voice}</option>
          ))}
        </select>
      </label>

      <label className="field">
        <span className="field-label">Скорость: ×{settings.tts_speed.toFixed(2)}</span>
        <input
          type="range"
          min={0.5}
          max={2}
          step={0.05}
          value={settings.tts_speed}
          onChange={(e) => setSettings({ ...settings, tts_speed: Number(e.target.value) })}
          onPointerUp={() => void save(settings)}
          onKeyUp={() => void save(settings)}
        />
      </label>

      <button type="button" className="btn" disabled={previewing} onClick={() => void preview()}>
        {previewing ? '⏳ Звучит…' : '▶ Прослушать голос'}
      </button>

      {error && <p className="status status-error">{error}</p>}
      <p className="sheet-hint">Озвучка платная (Yandex SpeechKit), месячный лимит символов общий. Голос применяется к новым озвучкам, скорость — сразу при воспроизведении.</p>
      <button type="button" className="btn" onClick={() => setShowDonate(true)}>
        💝 Поддержать проект
      </button>
    </section>
    <Usage />
    </>
  )
}

export default Settings