import { useEffect, useState } from 'react'
import { api } from './api'
import type { UsageStats } from './types'

function Usage() {
  const [stats, setStats] = useState<UsageStats | null>(null)

  useEffect(() => {
    // 403 для не-админа — раздел просто не показываем
    api<UsageStats>('/api/usage').then(setStats).catch(() => {})
  }, [])

  if (!stats) return null

  return (
    <section className="card">
      <h2 className="card-title">📊 Статистика за {stats.month}</h2>
      <p className="sheet-meta">
        Ходы: {stats.turns} · Озвучка: {stats.tts_chars.toLocaleString('ru-RU')} /{' '}
        {stats.char_cap.toLocaleString('ru-RU')} символов · Распознавания: {stats.stt}
      </p>
      <p className="sheet-meta">
        Донаты: {stats.donations_count} шт. · ⭐ {stats.donations_xtr}
      </p>
      {stats.users.length > 0 && (
        <div className="usage-scroll">
          <table className="usage-table">
            <thead>
              <tr>
                <th>Игрок</th>
                <th>Ходы</th>
                <th>Озвучка</th>
                <th>STT</th>
              </tr>
            </thead>
            <tbody>
              {stats.users.map((row) => (
                <tr key={row.tg_id}>
                  <td>{row.username ? `@${row.username}` : row.tg_id}</td>
                  <td>{row.turns}</td>
                  <td>{row.tts_chars.toLocaleString('ru-RU')}</td>
                  <td>{row.stt}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export default Usage
