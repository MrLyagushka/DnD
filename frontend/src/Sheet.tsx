import { useState } from 'react'
import { api } from './api'
import Select from './Select'
import type { CharacterSheet } from './types'

interface Props {
  sheet: CharacterSheet
  abilityNames: Record<string, string>
  difficultyNames: Record<string, string>
  onSheetUpdate?: (sheet: CharacterSheet) => void
}

function formatModifier(value: number): string {
  return value >= 0 ? `+${value}` : `${value}`
}

function Sheet({ sheet, abilityNames, difficultyNames, onSheetUpdate }: Props) {
  const [asiAbility, setAsiAbility] = useState('strength')
  const [asiBusy, setAsiBusy] = useState(false)
  const [asiError, setAsiError] = useState('')
  const is5e = sheet.system === '5e'

  const spendAsi = async () => {
    setAsiBusy(true)
    setAsiError('')
    try {
      const updated = await api<CharacterSheet>('/api/character/asi', {
        method: 'POST',
        body: JSON.stringify({ ability: asiAbility }),
      })
      onSheetUpdate?.(updated)
    } catch (err) {
      setAsiError(err instanceof Error ? err.message : 'Не удалось повысить характеристику')
    } finally {
      setAsiBusy(false)
    }
  }

  return (
    <>
      <section className="card">
        <h2 className="card-title">{sheet.name}</h2>
        <p className="sheet-meta">
          {is5e ? sheet.class_name : sheet.archetype_name}
          {is5e && sheet.race_name ? ` · ${sheet.race_name}` : ''} · уровень {sheet.level} ·{' '}
          {is5e ? `XP ${sheet.xp} (до следующего: ${sheet.xp_to_next})` : `XP ${sheet.xp}/${sheet.xp_to_next}`} · сложность:{' '}
          {difficultyNames[sheet.difficulty] ?? sheet.difficulty}
        </p>
        {is5e && (
          <p className="sheet-meta">🎖 Бонус мастерства: {formatModifier(sheet.proficiency_bonus ?? 2)}</p>
        )}
        {is5e && sheet.race_traits && sheet.race_traits.length > 0 && (
          <p className="sheet-hint">🧬 {sheet.race_traits.join(' · ')}</p>
        )}
        <p className="hp-line">
          {sheet.fallen ? '💀' : '❤️'} {sheet.hp} / {sheet.max_hp}
          {sheet.ac !== undefined ? ` · 🛡 КД ${sheet.ac}` : ''}
          {sheet.hardcore ? ' · хардкор' : ''}
        </p>
        {is5e && sheet.saves && sheet.skills ? (
          <ul className="ability-list">
            {Object.entries(sheet.stats).map(([key, score]) => (
              <li key={key} className="ability">
                <div className="ability-score">
                  <b>{formatModifier(sheet.modifiers[key] ?? 0)}</b>
                  <span>{score}</span>
                </div>
                <div className="ability-body">
                  <b>{abilityNames[key] ?? key}</b>
                  <ul>
                    <li className={sheet.saves_proficient?.includes(key) ? 'skill-proficient' : ''}>
                      <span>{sheet.saves_proficient?.includes(key) ? '● ' : '○ '}Спасбросок</span>
                      <span>{formatModifier(sheet.saves?.[key] ?? 0)}</span>
                    </li>
                    {sheet.skills
                      ?.filter((s) => s.ability === key)
                      .map((s) => (
                        <li key={s.key} className={s.proficient ? 'skill-proficient' : ''}>
                          <span>{s.proficient ? '● ' : '○ '}{s.name}</span>
                          <span>{formatModifier(s.bonus)}</span>
                        </li>
                      ))}
                  </ul>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="stat-grid">
            {Object.entries(sheet.stats).map(([key, score]) => (
              <div key={key} className="stat-cell">
                <span className="stat-name">{abilityNames[key] ?? key}</span>
                <span className="stat-score">{score}</span>
                <span className="stat-mod">{formatModifier(sheet.modifiers[key] ?? 0)}</span>
              </div>
            ))}
          </div>
        )}
        {sheet.backstory && <p className="backstory">{sheet.backstory}</p>}
      </section>

      {is5e && sheet.skills && (
        <section className="card">
          <h2 className="card-title">Класс и магия</h2>
          {sheet.hit_dice && (
            <p className="sheet-meta">
              🎲 Кости хитов: d{sheet.hit_dice.die}, осталось {sheet.hit_dice.total - sheet.hit_dice.spent}/{sheet.hit_dice.total}
            </p>
          )}
          {sheet.spell_slots && Object.keys(sheet.spell_slots).length > 0 && (
            <p className="sheet-meta">
              ✨ Ячейки:{' '}
              {Object.entries(sheet.spell_slots)
                .map(([lvl, s]) => `ур.${lvl}: ${s.max - s.used}/${s.max}`)
                .join(' · ')}
            </p>
          )}
          {sheet.spells && sheet.spells.length > 0 && (
            <p className="sheet-meta">
              🪄 Заклинания:{' '}
              {sheet.spells.map((s) => (s.level === 0 ? `${s.name} (фокус)` : `${s.name} (ур.${s.level})`)).join(' · ')}
            </p>
          )}
          {sheet.subclass && (
            <>
              <p className="sheet-meta">🎖 Подкласс: {sheet.subclass.name}</p>
              {sheet.subclass.features.length > 0 ? (
                <ul className="feature-list">
                  {sheet.subclass.features.map((f) => (
                    <li key={f.name}><b>{f.name}</b> — {f.description}</li>
                  ))}
                </ul>
              ) : (
                <p className="sheet-hint">Умения подкласса откроются с {sheet.subclass.grant_level} уровня.</p>
              )}
            </>
          )}
          {(sheet.pending_asi ?? 0) > 0 && (
            <div className="asi-block">
              <p className="status-ok">📈 Повышение характеристик: +2 к одной (осталось {sheet.pending_asi})</p>
              <div className="chat-input-row">
                <Select
                  ariaLabel="Характеристика для повышения"
                  value={asiAbility}
                  onChange={setAsiAbility}
                  options={Object.entries(sheet.stats).map(([key, score]) => ({
                    value: key,
                    label: `${abilityNames[key] ?? key} (${score})`,
                    disabled: score > 18,
                  }))}
                />
                <button type="button" className="btn" disabled={asiBusy} onClick={() => void spendAsi()}>
                  {asiBusy ? '…' : '+2'}
                </button>
              </div>
              {asiError && <p className="status status-error">{asiError}</p>}
            </div>
          )}
        </section>
      )}

      <section className="card">
        <h2 className="card-title">Снаряжение</h2>
        <p className="inventory">
          🎒 {sheet.inventory.length > 0 ? sheet.inventory.join(', ') : 'пусто'}
        </p>
        <p className="sheet-hint">🎲 Проверки и броски кубиков делает рассказчик в чате.</p>
      </section>
    </>
  )
}

export default Sheet
