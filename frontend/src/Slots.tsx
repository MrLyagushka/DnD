import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import type { SlotsResponse } from './types'

interface Props {
  onOpen: (campaignId: number | null) => void
}

function Slots({ onOpen }: Props) {
  const [data, setData] = useState<SlotsResponse | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api<SlotsResponse>('/api/slots')
      .then(setData)
      .catch((err: Error) => setError(err.message))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const select = async (id: number) => {
    setBusy(true)
    setError('')
    try {
      await api(`/api/slots/${id}/select`, { method: 'POST' })
      onOpen(id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось переключить игру')
      setBusy(false)
    }
  }

  const create = async () => {
    setBusy(true)
    setError('')
    try {
      const slot = await api<{ id: number }>('/api/slots', { method: 'POST', body: '{}' })
      onOpen(slot.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось создать игру')
      setBusy(false)
    }
  }

  const invite = async (id: number) => {
    setError('')
    try {
      const { link } = await api<{ link: string }>(`/api/slots/${id}/invite`, { method: 'POST' })
      window.prompt('Отправь эту ссылку другу', link)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось создать приглашение')
    }
  }

  const remove = async (id: number) => {
    const slot = data?.slots.find((s) => s.id === id)
    if (!window.confirm(slot && !slot.owner ? 'Выйти из совместной игры?' : `Удалить игру «${slot?.name ?? id}» целиком? Персонаж, история и журнал мира исчезнут навсегда.`)) return
    setBusy(true)
    setError('')
    try {
      const res = await api<{ active_campaign_id: number | null }>(`/api/slots/${id}`, { method: 'DELETE' })
      load()
      if (slot?.active) onOpen(res.active_campaign_id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось удалить игру')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <h2 className="card-title">🎮 Мои игры</h2>
      {!data && !error && <p>Загружаем список игр…</p>}
      {data && data.slots.length === 0 && <p>Пока нет ни одной игры — начни новую.</p>}
      <div className="slot-list">
        {data?.slots.map((slot) => (
          <div key={slot.id} className={`slot-item${slot.active ? ' slot-active' : ''}`}>
            <div className="slot-info">
              <strong>{slot.dead ? '💀 ' : ''}{slot.name}{slot.dead ? ' (мир погиб)' : slot.hardcore ? ' (хардкор)' : ''}</strong>
              <span className="slot-meta">
                {slot.character
                  ? `${slot.character.archetype_name} · уровень ${slot.character.level} · HP ${slot.character.hp}/${slot.character.max_hp}`
                  : 'персонаж ещё не создан'}
                {slot.last_played ? ` · ${new Date(slot.last_played).toLocaleDateString('ru-RU')}` : ''}
              </span>
            </div>
            <div className="slot-actions">
              <button type="button" className="btn" disabled={busy || slot.active} onClick={() => void select(slot.id)}>
                {slot.active ? '✓ активна' : '▶ Играть'}
              </button>
              {slot.owner && (
                <button type="button" className="btn" disabled={busy} onClick={() => void invite(slot.id)} title="Пригласить">
                  🔗
                </button>
              )}
              <button type="button" className="btn slot-delete" disabled={busy} onClick={() => void remove(slot.id)} title="Удалить игру">
                🗑
              </button>
            </div>
          </div>
        ))}
      </div>
      {error && <p className="status status-error">{error}</p>}
      <button
        type="button"
        className="btn"
        disabled={busy || (data ? data.slots.length >= data.max_slots : false)}
        onClick={() => void create()}
      >
        ＋ Новая игра{data ? ` (${data.slots.length}/${data.max_slots})` : ''}
      </button>
    </section>
  )
}

export default Slots