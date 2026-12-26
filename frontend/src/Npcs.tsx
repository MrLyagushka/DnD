import { useEffect, useState } from 'react'
import { api } from './api'
import type { CharacterSheet, Npc } from './types'

const signed = (score: number) => {
  const mod = Math.floor((score - 10) / 2)
  return mod >= 0 ? `+${mod}` : `${mod}`
}

// sheet меняется после каждого хода — по нему и перечитываем
function Npcs({ sheet, abilityNames }: { sheet: CharacterSheet; abilityNames: Record<string, string> }) {
  const [npcs, setNpcs] = useState<Npc[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let stale = false
    api<{ npcs: Npc[] }>('/api/game/npcs')
      .then((data) => {
        if (stale) return
        setNpcs(data.npcs)
        setError('')
      })
      .catch((err: Error) => {
        if (!stale) setError(err.message)
      })
    return () => {
      stale = true
    }
  }, [sheet])

  if (error) return <section className="card"><p className="status status-error">{error}</p></section>
  if (npcs.length === 0) return null
  return (
    <section className="card">
      <h2 className="card-title">👥 Персонажи мира</h2>
      {npcs.map((npc) => (
        <details key={npc.name} className="npc">
          <summary>
            {npc.hp <= 0 ? '💀 ' : ''}
            {npc.name} <span className="sheet-hint">HP {npc.hp}/{npc.max_hp}, КД {npc.ac}</span>
          </summary>
          {npc.role && <p>{npc.role}</p>}
          {npc.attitude && <p className="sheet-meta">Отношение: {npc.attitude}</p>}
          <div className="stat-grid">
            {Object.entries(npc.stats).map(([key, score]) => (
              <div key={key} className="stat-cell">
                <span className="stat-name">{abilityNames[key] ?? key}</span>
                <span className="stat-score">{score}</span>
                <span className="stat-mod">{signed(score)}</span>
              </div>
            ))}
          </div>
          <p className="sheet-meta">🎒 {npc.inventory.join(', ') || 'пусто'}</p>
        </details>
      ))}
    </section>
  )
}

export default Npcs
