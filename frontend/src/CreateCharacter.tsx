import { useEffect, useState } from 'react'
import { api } from './api'
import Select from './Select'
import type { CharacterSheet, Rules } from './types'

interface Props {
  onCreated: (sheet: CharacterSheet) => void
}

const SUGGESTED: Record<string, Record<string, number>> = {
  warrior: { strength: 15, constitution: 14, dexterity: 13, wisdom: 12, charisma: 10, intelligence: 8 },
  rogue: { dexterity: 15, charisma: 14, constitution: 13, intelligence: 12, wisdom: 10, strength: 8 },
  mage: { intelligence: 15, wisdom: 14, constitution: 13, dexterity: 12, charisma: 10, strength: 8 },
  ranger: { dexterity: 15, wisdom: 14, constitution: 13, strength: 12, intelligence: 10, charisma: 8 },
  barbarian: { strength: 15, constitution: 14, dexterity: 13, wisdom: 12, charisma: 10, intelligence: 8 },
  bard: { charisma: 15, dexterity: 14, constitution: 13, intelligence: 12, wisdom: 10, strength: 8 },
  cleric: { wisdom: 15, constitution: 14, strength: 13, charisma: 12, dexterity: 10, intelligence: 8 },
  druid: { wisdom: 15, constitution: 14, dexterity: 13, intelligence: 12, charisma: 10, strength: 8 },
  monk: { dexterity: 15, wisdom: 14, constitution: 13, strength: 12, intelligence: 10, charisma: 8 },
  paladin: { strength: 15, charisma: 14, constitution: 13, wisdom: 12, dexterity: 10, intelligence: 8 },
  sorcerer: { charisma: 15, constitution: 14, dexterity: 13, wisdom: 12, intelligence: 10, strength: 8 },
  warlock: { charisma: 15, constitution: 14, dexterity: 13, wisdom: 12, intelligence: 10, strength: 8 },
}

function formatMod(value: number): string {
  const mod = Math.floor((value - 10) / 2)
  return mod >= 0 ? `+${mod}` : `${mod}`
}

function CreateCharacter({ onCreated }: Props) {
  const [rules, setRules] = useState<Rules | null>(null)
  const [name, setName] = useState('')
  const [archetype, setArchetype] = useState('')
  const [backstory, setBackstory] = useState('')
  const [difficulty, setDifficulty] = useState('normal')
  const [race, setRace] = useState('')
  const [subclass, setSubclass] = useState('')
  const [racePlus, setRacePlus] = useState<string[]>([])
  const [ancestry, setAncestry] = useState('')
  const [stats, setStats] = useState<Record<string, number>>({})
  const [chosenSkills, setChosenSkills] = useState<string[]>([])
  const [chosenCantrips, setChosenCantrips] = useState<string[]>([])
  const [chosenSpells, setChosenSpells] = useState<string[]>([])
  const [premise, setPremise] = useState('')
  const [storyTitle, setStoryTitle] = useState('')
  const [storyText, setStoryText] = useState('')
  const [hardcore, setHardcore] = useState(false)
  const [generated, setGenerated] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const applyClass = (data: Rules, key: string) => {
    const abilities = Object.keys(data.abilities)
    const preset = SUGGESTED[key]
    setStats(preset ? { ...preset } : Object.fromEntries(abilities.map((a) => [a, 10])))
    setChosenSkills((data.classes?.[key]?.skills ?? []).slice(0, 2))
    const casting = data.classes?.[key]?.casting
    const cantrips = casting && casting.table !== 'half' ? 2 : 0
    const spells = casting ? 2 : 0
    const classCantrips = Object.entries(data.spells ?? {})
      .filter(([, s]) => s.level === 0 && s.classes.includes(key))
      .map(([k]) => k)
    const classSpells = Object.entries(data.spells ?? {})
      .filter(([, s]) => s.level === 1 && s.classes.includes(key))
      .map(([k]) => k)
    setChosenCantrips(classCantrips.slice(0, cantrips))
    setChosenSpells(classSpells.slice(0, spells))
    setSubclass(Object.keys(data.subclasses?.[key] ?? {})[0] ?? '')
  }

  useEffect(() => {
    api<Rules>('/api/rules')
      .then((data) => {
        setRules(data)
        const first = Object.keys(data.classes ?? {})[0] ?? ''
        setArchetype(first)
        applyClass(data, first)
      })
      .catch((err: Error) => setError(err.message))
  }, [])

  const selectClass = (key: string) => {
    if (!rules) return
    setArchetype(key)
    applyClass(rules, key)
  }

  const selectRace = (key: string) => {
    if (!rules) return
    setRace(key)
    const info = rules.races?.[key]
    if (info?.flexible) {
      const flex = info.flexible
      setRacePlus(Object.keys(rules.abilities).filter((a) => !flex.exclude.includes(a)).slice(0, flex.count))
    } else {
      setRacePlus([])
    }
    setAncestry(info?.ancestry ? (Object.keys(rules.dragon_ancestries ?? {})[0] ?? '') : '')
  }

  const generate = async () => {
    setGenerating(true)
    setError('')
    try {
      const data = await api<{ title: string; story: string }>('/api/story/generate', {
        method: 'POST',
        body: JSON.stringify({ premise }),
      })
      setStoryTitle(data.title)
      setStoryText(data.story)
      setGenerated(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сгенерировать историю')
    } finally {
      setGenerating(false)
    }
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const payload: Record<string, unknown> = {
        name,
        archetype,
        backstory,
        difficulty,
        system: '5e',
        stats,
        skills: chosenSkills,
        story: storyText.trim(),
        story_title: storyTitle.trim(),
        hardcore,
      }
      if (race) payload.race = race
      if (subclass) payload.subclass = subclass
      if (racePlus.length > 0) payload.race_plus = racePlus
      if (ancestry) payload.ancestry = ancestry
      if (rules?.classes?.[archetype]?.casting) payload.spells = [...chosenCantrips, ...chosenSpells]
      const sheet = await api<CharacterSheet>('/api/character', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      onCreated(sheet)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось создать персонажа')
      setBusy(false)
    }
  }

  if (!rules) {
    return <section className="card">{error ? <p className="status status-error">{error}</p> : <p>Загружаем классы…</p>}</section>
  }

  const skillNames = Object.fromEntries((rules.skills ?? []).map((s) => [s.key, s.name]))
  const skillAbilities = Object.fromEntries((rules.skills ?? []).map((s) => [s.key, s.ability]))
  const abilityNames = rules.abilities
  const classSkills = rules.classes?.[archetype]?.skills ?? []
  const casting = rules.classes?.[archetype]?.casting ?? null
  const needCantrips = casting && casting.table !== 'half' ? 2 : 0
  const needSpells = casting ? 2 : 0
  const cantripOptions = Object.entries(rules.spells ?? {}).filter(
    ([, s]) => s.level === 0 && s.classes.includes(archetype),
  )
  const spellOptions = Object.entries(rules.spells ?? {}).filter(
    ([, s]) => s.level === 1 && s.classes.includes(archetype),
  )

  const pointBuy = rules.point_buy ?? { budget: 27, min: 8, max: 15, costs: {} }
  const cost = (value: number) => pointBuy.costs[String(value)] ?? 0
  const spent = Object.values(stats).reduce((sum, v) => sum + cost(v), 0)
  const remaining = pointBuy.budget - spent
  const raceInfo = race ? rules.races?.[race] : undefined
  const raceBonuses: Record<string, number> = { ...(raceInfo?.bonuses ?? {}) }
  if (raceInfo?.flexible) {
    for (const key of racePlus) raceBonuses[key] = (raceBonuses[key] ?? 0) + raceInfo.flexible.amount
  }
  const raceReady = !raceInfo?.flexible || racePlus.length === raceInfo.flexible.count

  const changeStat = (key: string, delta: number) => {
    setStats((prev) => {
      const current = prev[key] ?? pointBuy.min
      const next = current + delta
      if (next < pointBuy.min || next > pointBuy.max) return prev
      const extra = cost(next) - cost(current)
      const used = Object.values(prev).reduce((sum, v) => sum + cost(v), 0)
      if (extra > pointBuy.budget - used) return prev
      return { ...prev, [key]: next }
    })
  }

  const toggleSkill = (key: string) => {
    setChosenSkills((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < 2 ? [...prev, key] : prev,
    )
  }

  const toggleCantrip = (key: string) => {
    setChosenCantrips((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < needCantrips ? [...prev, key] : prev,
    )
  }

  const toggleSpell = (key: string) => {
    setChosenSpells((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < needSpells ? [...prev, key] : prev,
    )
  }

  const spellsReady = !casting || (chosenCantrips.length === needCantrips && chosenSpells.length === needSpells)

  return (
    <form className="card" onSubmit={submit}>
      <h2 className="card-title">Создание персонажа</h2>

      <label className="field">
        <span className="field-label">Имя</span>
        <input
          className="input"
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={40}
          required
          placeholder="Как тебя зовут, искатель приключений?"
        />
      </label>

      <div className="field">
        <span className="field-label">Класс</span>
        <Select
          ariaLabel="Класс"
          value={archetype}
          onChange={selectClass}
          options={Object.entries(rules.classes ?? {}).map(([key, c]) => ({
            value: key,
            label: c.name,
            sub: `Кость хитов d${c.hit_die} · ${c.casting ? 'магия' : 'без магии'} · навыков на выбор: ${c.skills.length}`,
          }))}
        />
      </div>

      <div className="field">
        <span className="field-label">Подкласс</span>
        <Select
          ariaLabel="Подкласс"
          value={subclass}
          onChange={setSubclass}
          options={Object.entries(rules.subclasses?.[archetype] ?? {}).map(([key, s]) => ({
            value: key,
            label: s.name,
            sub: `умения с ${s.grant_level} уровня`,
          }))}
        />
      </div>

      <div className="field">
        <span className="field-label">Раса</span>
        <Select
          ariaLabel="Раса"
          value={race}
          onChange={selectRace}
          options={[
            { value: '', label: '— без расы —' },
            ...Object.entries(rules.races ?? {}).map(([key, r]) => ({
              value: key,
              label: r.name,
              sub: r.description,
            })),
          ]}
        />
      </div>

      {raceInfo?.flexible && (
        <div className="field">
          <span className="field-label">Полуэльф: +1 к двум характеристикам</span>
          <div className="chat-input-row">
            {Array.from({ length: raceInfo.flexible.count }, (_, i) => (
              <Select
                key={i}
                ariaLabel={`Бонус +1 (${i + 1})`}
                value={racePlus[i] ?? ''}
                onChange={(value) => setRacePlus((prev) => prev.map((old, j) => (j === i ? value : old)))}
                options={Object.entries(abilityNames)
                  .filter(([key]) => !raceInfo.flexible!.exclude.includes(key) && key !== racePlus[1 - i])
                  .map(([key, name]) => ({ value: key, label: name }))}
              />
            ))}
          </div>
        </div>
      )}

      {raceInfo?.ancestry && (
        <div className="field">
          <span className="field-label">Драконий предок (дыхание и сопротивление)</span>
          <Select
            ariaLabel="Драконий предок"
            value={ancestry}
            onChange={setAncestry}
            options={Object.entries(rules.dragon_ancestries ?? {}).map(([key, a]) => ({
              value: key,
              label: a.name,
              sub: `${a.damage} · ${a.breath}`,
            }))}
          />
        </div>
      )}

      <span className="field-label">Характеристики (покупка очков: 8–15)</span>
      <p className="points-left">
        Осталось очков: <b>{remaining}</b> из {pointBuy.budget}
      </p>
      <div className="stats-grid">
        {Object.keys(abilityNames).map((key) => {
          const value = stats[key] ?? pointBuy.min
          const effective = Math.min(20, value + (raceBonuses[key] ?? 0))
          return (
            <div key={key} className="stat-row">
              <span className="stat-row-name">{abilityNames[key]}</span>
              <button
                type="button"
                className="stat-step"
                aria-label={`Уменьшить: ${abilityNames[key]}`}
                disabled={value <= pointBuy.min}
                onClick={() => changeStat(key, -1)}
              >
                −
              </button>
              <span className="stat-value">{value}</span>
              <button
                type="button"
                className="stat-step"
                aria-label={`Увеличить: ${abilityNames[key]}`}
                disabled={value >= pointBuy.max || cost(value + 1) - cost(value) > remaining}
                onClick={() => changeStat(key, 1)}
              >
                +
              </button>
              <span className="stat-row-mod">{formatMod(effective)}</span>
            </div>
          )
        })}
      </div>

      <span className="field-label">Навыки класса — выбери 2</span>
      <div className="skill-chips">
        {classSkills.map((key) => {
          const selected = chosenSkills.includes(key)
          return (
            <button
              key={key}
              type="button"
              className={`skill-chip${selected ? ' selected' : ''}`}
              disabled={!selected && chosenSkills.length >= 2}
              onClick={() => toggleSkill(key)}
            >
              {selected ? '✓ ' : ''}{skillNames[key] ?? key}
              <span className="skill-chip-ability">{abilityNames[skillAbilities[key]] ?? ''}</span>
            </button>
          )
        })}
      </div>

      {casting && (
        <>
          {needCantrips > 0 && (
            <>
              <span className="field-label">Фокусы — выбери {needCantrips} (бесплатные)</span>
              <div className="skill-chips">
                {cantripOptions.map(([key, s]) => {
                  const selected = chosenCantrips.includes(key)
                  return (
                    <button
                      key={key}
                      type="button"
                      className={`skill-chip${selected ? ' selected' : ''}`}
                      disabled={!selected && chosenCantrips.length >= needCantrips}
                      onClick={() => toggleCantrip(key)}
                    >
                      {selected ? '✓ ' : ''}{s.name}
                    </button>
                  )
                })}
              </div>
            </>
          )}
          <span className="field-label">Заклинания 1 круга — выбери {needSpells}</span>
          <div className="skill-chips">
            {spellOptions.map(([key, s]) => {
              const selected = chosenSpells.includes(key)
              return (
                <button
                  key={key}
                  type="button"
                  className={`skill-chip${selected ? ' selected' : ''}`}
                  disabled={!selected && chosenSpells.length >= needSpells}
                  onClick={() => toggleSpell(key)}
                >
                  {selected ? '✓ ' : ''}{s.name}
                </button>
              )
            })}
          </div>
          {casting.table === 'half' && (
            <p className="sheet-hint">Ячейки заклинаний появятся со 2 уровня.</p>
          )}
          {casting.table === 'pact' && (
            <p className="sheet-hint">Магия договора: ячейки восстанавливаются на коротком отдыхе.</p>
          )}
        </>
      )}

      <label className="field">
        <span className="field-label">Предыстория (рассказчик вплетёт её в мир)</span>
        <textarea
          className="input"
          value={backstory}
          onChange={(e) => setBackstory(e.target.value)}
          maxLength={1000}
          rows={3}
          placeholder="Откуда ты родом и что ищешь?"
        />
      </label>

      <label className="field">
        <span className="field-label">Подробности новой истории (задумка: мир, тон, завязка)</span>
        <textarea
          className="input"
          value={premise}
          onChange={(e) => setPremise(e.target.value)}
          maxLength={2000}
          rows={3}
          placeholder="Во что хочется поиграть? Например: мрачное фэнтези про болотный город, где пропадают дети…"
        />
      </label>
      <button
        className="btn btn-secondary"
        type="button"
        disabled={generating || !premise.trim()}
        onClick={() => void generate()}
      >
        {generating ? 'Генерируем…' : generated ? '🔄 Сгенерировать ещё вариант' : '✨ Сгенерировать историю'}
      </button>

      {generated && (
        <div className="story-preview">
          <label className="field">
            <span className="field-label">Название кампании</span>
            <input
              className="input"
              value={storyTitle}
              onChange={(e) => setStoryTitle(e.target.value)}
              maxLength={60}
            />
          </label>
          <label className="field">
            <span className="field-label">Завязка — можно отредактировать под себя</span>
            <textarea
              className="input"
              value={storyText}
              onChange={(e) => setStoryText(e.target.value)}
              maxLength={4000}
              rows={7}
            />
          </label>
          <p className="story-secret-note">🔒 Секрет мастера сгенерирован и скрыт: рассказчик знает его, ты — нет.</p>
        </div>
      )}

      <div className="field">
        <span className="field-label">Сложность</span>
        <Select
          ariaLabel="Сложность"
          value={difficulty}
          onChange={setDifficulty}
          options={Object.entries(rules.difficulties).map(([key, label]) => ({ value: key, label }))}
        />
      </div>

      {error && <p className="status status-error">{error}</p>}
      <label className="hardcore-toggle">
        <input type="checkbox" checked={hardcore} onChange={(e) => setHardcore(e.target.checked)} />
        <span>
          <b>💀 Хардкор</b>
          <span className="sheet-hint">Смерть окончательна: мир останется только для чтения.</span>
        </span>
      </label>
      <button
        className="btn"
        type="submit"
        disabled={busy || !name.trim() || chosenSkills.length !== 2 || !spellsReady || !raceReady}
      >
        {busy ? 'Создаём…' : 'Начать приключение'}
      </button>
    </form>
  )
}

export default CreateCharacter