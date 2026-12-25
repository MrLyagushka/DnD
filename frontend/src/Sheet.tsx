import { useState } from 'react'
import { api } from './api'
import type { CharacterSheet, RollResponse } from './types'

interface Props {
  sheet: CharacterSheet
  abilityNames: Record<string, string>
  difficultyNames: Record<string, string>
}

function formatModifier(value: number): string {
  return value >= 0 ? `+${value}` : `${value}`
}

function Sheet({ sheet, abilityNames, difficultyNames }: Props) {
  const [ability, setAbility] = useState('strength')
  const [dc, setDc] = useState(10)
  const [advantage, setAdvantage] = useState(false)
  const [disadvantage, setDisadvantage] = useState(false)
  const [notation, setNotation] = useState('1d20')
  const [roll, setRoll] = useState<RollResponse | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const doRoll = async (body: Record<string, unknown>) => {
    setBusy(true)
    setError('')
    try {
      setRoll(await api<RollResponse>('/api/game/roll', { method: 'POST', body: JSON.stringify(body) }))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Бросок не удался')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="card">
        <h2 className="card-title">{sheet.name}</h2>
        <p className="sheet-meta">
          {sheet.archetype_name} · уровень {sheet.level} · XP {sheet.xp} · сложность:{' '}
          {difficultyNames[sheet.difficulty] ?? sheet.difficulty}
        </p>
        <p className="hp-line">❤️ {sheet.hp} / {sheet.max_hp}</p>
        <div className="stat-grid">
          {Object.entries(sheet.stats).map(([key, score]) => (
            <button
              key={key}
              type="button"
              className={`stat-cell${ability === key ? ' selected' : ''}`}
              onClick={() => setAbility(key)}
              title="Выбрать для проверки"
            >
              <span className="stat-name">{abilityNames[key] ?? key}</span>
              <span className="stat-score">{score}</span>
              <span className="stat-mod">{formatModifier(sheet.modifiers[key] ?? 0)}</span>
            </button>
          ))}
        </div>
        {sheet.backstory && <p className="backstory">{sheet.backstory}</p>}
      </section>

      <section className="card">
        <h2 className="card-title">Способности и снаряжение</h2>
        <ul className="soon-list">
          {sheet.abilities.map((a) => <li key={a}>{a}</li>)}
        </ul>
        <p className="inventory">🎒 {sheet.inventory.join(', ')}</p>
      </section>

      <section className="card">
        <h2 className="card-title">Броски</h2>
        <div className="roll-controls">
          <label className="field">
            <span className="field-label">Проверка: {abilityNames[ability] ?? ability}</span>
            <span className="field-label">DC</span>
            <input
              className="input"
              type="number"
              min={1}
              max={30}
              value={dc}
              onChange={(e) => setDc(Number(e.target.value))}
            />
          </label>
          <label className="check-line">
            <input type="checkbox" checked={advantage} onChange={(e) => setAdvantage(e.target.checked)} />
            Преимущество
          </label>
          <label className="check-line">
            <input type="checkbox" checked={disadvantage} onChange={(e) => setDisadvantage(e.target.checked)} />
            Помеха
          </label>
          <button
            className="btn"
            type="button"
            disabled={busy}
            onClick={() => doRoll({ kind: 'check', ability, dc, advantage, disadvantage })}
          >
            Бросить d20
          </button>
        </div>
        <div className="roll-controls">
          <label className="field">
            <span className="field-label">Кубики (нотация)</span>
            <input
              className="input"
              value={notation}
              onChange={(e) => setNotation(e.target.value)}
              maxLength={20}
              placeholder="2d6+3"
            />
          </label>
          <button className="btn" type="button" disabled={busy} onClick={() => doRoll({ kind: 'dice', notation })}>
            Бросить кубики
          </button>
        </div>

        {error && <p className="status status-error">{error}</p>}
        {roll && roll.kind === 'check' && (
          <div className={`roll-result ${roll.result.success ? 'ok' : 'fail'}`}>
            <p className="roll-title">
              {roll.ability_name}: d20 [{roll.result.rolls.join(', ')}] → {roll.result.kept}{' '}
              {formatModifier(roll.result.modifier)} = <strong>{roll.result.total}</strong> vs DC {roll.result.dc}
            </p>
            <p className="status">
              {roll.result.critical ? '🎉 Критический успех!' : roll.result.fumble ? '💀 Критический провал!' : roll.result.success ? '✅ Успех' : '❌ Провал'}
            </p>
          </div>
        )}
        {roll && roll.kind === 'dice' && (
          <div className="roll-result ok">
            <p className="roll-title">
              {roll.result.notation}: [{roll.result.rolls.join(', ')}]{roll.result.modifier !== 0 && ` ${formatModifier(roll.result.modifier)}`} = <strong>{roll.result.total}</strong>
            </p>
          </div>
        )}
      </section>
    </>
  )
}

export default Sheet