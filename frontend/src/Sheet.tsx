import type { CharacterSheet } from './types'

interface Props {
  sheet: CharacterSheet
  abilityNames: Record<string, string>
  difficultyNames: Record<string, string>
}

function formatModifier(value: number): string {
  return value >= 0 ? `+${value}` : `${value}`
}

function Sheet({ sheet, abilityNames, difficultyNames }: Props) {
  return (
    <>
      <section className="card">
        <h2 className="card-title">{sheet.name}</h2>
        <p className="sheet-meta">
          {sheet.archetype_name} · уровень {sheet.level} · XP {sheet.xp}/{sheet.xp_to_next} · сложность:{' '}
          {difficultyNames[sheet.difficulty] ?? sheet.difficulty}
        </p>
        <p className="hp-line">❤️ {sheet.hp} / {sheet.max_hp}</p>
        <div className="stat-grid">
          {Object.entries(sheet.stats).map(([key, score]) => (
            <div key={key} className="stat-cell">
              <span className="stat-name">{abilityNames[key] ?? key}</span>
              <span className="stat-score">{score}</span>
              <span className="stat-mod">{formatModifier(sheet.modifiers[key] ?? 0)}</span>
            </div>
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
        <p className="sheet-hint">🎲 Проверки и броски кубиков делает рассказчик в чате.</p>
      </section>
    </>
  )
}

export default Sheet
