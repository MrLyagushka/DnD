import { useEffect, useState } from 'react'
import { api } from './api'
import type { CharacterSheet, Rules } from './types'

interface Props {
  onCreated: (sheet: CharacterSheet) => void
}

const SUGGESTED: Record<string, Record<string, number>> = {
  warrior: { strength: 15, constitution: 14, dexterity: 13, wisdom: 12, charisma: 10, intelligence: 8 },
  rogue: { dexterity: 15, charisma: 14, constitution: 13, intelligence: 12, wisdom: 10, strength: 8 },
  mage: { intelligence: 15, wisdom: 14, constitution: 13, dexterity: 12, charisma: 10, strength: 8 },
  ranger: { dexterity: 15, wisdom: 14, constitution: 13, strength: 12, intelligence: 10, charisma: 8 },
}

function suggestedArray(archetype: string, abilities: string[], array: number[]): Record<string, number> {
  const preset = SUGGESTED[archetype]
  if (preset) return { ...preset }
  return Object.fromEntries(abilities.map((key, i) => [key, array[i] ?? 10]))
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
  const [system, setSystem] = useState<'demo' | '5e'>('5e')
  const [race, setRace] = useState('')
  const [arrayAssign, setArrayAssign] = useState<Record<string, number>>({})
  const [chosenSkills, setChosenSkills] = useState<string[]>([])
  const [premise, setPremise] = useState('')
  const [storyTitle, setStoryTitle] = useState('')
  const [storyText, setStoryText] = useState('')
  const [generated, setGenerated] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<Rules>('/api/rules')
      .then((data) => {
        setRules(data)
        const first = data.archetypes[0]?.key ?? ''
        setArchetype(first)
        setArrayAssign(suggestedArray(first, Object.keys(data.abilities), data.standard_array ?? []))
        setChosenSkills((data.classes?.[first]?.skills ?? []).slice(0, 2))
      })
      .catch((err: Error) => setError(err.message))
  }, [])

  const selectArchetype = (key: string) => {
    if (!rules) return
    setArchetype(key)
    setArrayAssign(suggestedArray(key, Object.keys(rules.abilities), rules.standard_array ?? []))
    setChosenSkills((rules.classes?.[key]?.skills ?? []).slice(0, 2))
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
        system,
        story: storyText.trim(),
        story_title: storyTitle.trim(),
      }
      if (system === '5e') {
        payload.stats = arrayAssign
        payload.skills = chosenSkills
        if (race) payload.race = race
      }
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
    return <section className="card">{error ? <p className="status status-error">{error}</p> : <p>Загружаем архетипы…</p>}</section>
  }

  const skillNames = Object.fromEntries((rules.skills ?? []).map((s) => [s.key, s.name]))
  const skillAbilities = Object.fromEntries((rules.skills ?? []).map((s) => [s.key, s.ability]))
  const abilityNames = rules.abilities
  const standardArray = rules.standard_array ?? [15, 14, 13, 12, 10, 8]
  const classSkills = rules.classes?.[archetype]?.skills ?? []
  const is5e = system === '5e'

  const toggleSkill = (key: string) => {
    setChosenSkills((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : prev.length < 2 ? [...prev, key] : prev,
    )
  }

  const setAbilityValue = (ability: string, value: number) => {
    setArrayAssign((prev) => {
      const next = { ...prev }
      for (const key of Object.keys(next)) {
        if (key !== ability && next[key] === value) next[key] = prev[ability]
      }
      next[ability] = value
      return next
    })
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2 className="card-title">Создание персонажа</h2>

      <span className="field-label">Правила</span>
      <div className="archetype-list">
        {Object.entries(rules.systems ?? { demo: 'Демо (лайт)', '5e': 'DnD 5e (ядро)' }).map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={`archetype-option${system === key ? ' selected' : ''}`}
            onClick={() => setSystem(key as 'demo' | '5e')}
          >
            <strong>{label}</strong>
            <span className="archetype-desc">
              {key === '5e'
                ? '18 навыков, мастерство, ячейки заклинаний, отдых, повышения характеристик'
                : 'Упрощённая система: проверки, бой, уровни +3 HP'}
            </span>
          </button>
        ))}
      </div>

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

      <span className="field-label">{is5e ? 'Класс' : 'Архетип'}</span>
      <div className="archetype-list">
        {rules.archetypes.map((a) => (
          <button
            key={a.key}
            type="button"
            className={`archetype-option${archetype === a.key ? ' selected' : ''}`}
            onClick={() => selectArchetype(a.key)}
          >
            <strong>{a.name}</strong>
            <span className="archetype-desc">{a.description}</span>
            <span className="archetype-meta">
              {is5e && rules.classes?.[a.key]
                ? `Кость хитов d${rules.classes[a.key].hit_die} · навыков на выбор: ${rules.classes[a.key].skills.length}${rules.classes[a.key].casting ? ' · магия' : ''}`
                : `HP ${a.max_hp} · ${a.abilities.join(' · ')}`}
            </span>
          </button>
        ))}
      </div>

      {is5e && (
        <>
          <label className="field">
            <span className="field-label">Раса</span>
            <select className="input" value={race} onChange={(e) => setRace(e.target.value)}>
              <option value="">— без расы —</option>
              {Object.entries(rules.races ?? {}).map(([key, r]) => (
                <option key={key} value={key}>
                  {r.name} · {r.description}
                </option>
              ))}
            </select>
          </label>

          <span className="field-label">Характеристики (расставь значения 15/14/13/12/10/8)</span>
          <div className="array-grid">
            {Object.keys(abilityNames).map((key) => (
              <div key={key} className="array-row">
                <span className="array-name">{abilityNames[key]}</span>
                <select
                  className="input array-select"
                  value={arrayAssign[key] ?? 10}
                  onChange={(e) => setAbilityValue(key, Number(e.target.value))}
                >
                  {standardArray.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
                <span className="array-mod">{formatMod(arrayAssign[key] ?? 10)}</span>
              </div>
            ))}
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

      <label className="field">
        <span className="field-label">Сложность</span>
        <select className="input" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
          {Object.entries(rules.difficulties).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </label>

      {error && <p className="status status-error">{error}</p>}
      <button className="btn" type="submit" disabled={busy || !name.trim() || (is5e && chosenSkills.length !== 2)}>
        {busy ? 'Создаём…' : 'Начать приключение'}
      </button>
    </form>
  )
}

export default CreateCharacter
