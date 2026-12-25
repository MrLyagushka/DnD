import { useEffect, useState } from 'react'
import { api } from './api'
import type { CharacterSheet, Rules } from './types'

interface Props {
  onCreated: (sheet: CharacterSheet) => void
}

function CreateCharacter({ onCreated }: Props) {
  const [rules, setRules] = useState<Rules | null>(null)
  const [name, setName] = useState('')
  const [archetype, setArchetype] = useState('')
  const [backstory, setBackstory] = useState('')
  const [difficulty, setDifficulty] = useState('normal')
  const [system, setSystem] = useState<'demo' | '5e'>('5e')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<Rules>('/api/rules')
      .then((data) => {
        setRules(data)
        setArchetype(data.archetypes[0]?.key ?? '')
      })
      .catch((err: Error) => setError(err.message))
  }, [])

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const sheet = await api<CharacterSheet>('/api/character', {
        method: 'POST',
        body: JSON.stringify({ name, archetype, backstory, difficulty, system }),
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

      <span className="field-label">Архетип</span>
      <div className="archetype-list">
        {rules.archetypes.map((a) => (
          <button
            key={a.key}
            type="button"
            className={`archetype-option${archetype === a.key ? ' selected' : ''}`}
            onClick={() => setArchetype(a.key)}
          >
            <strong>{a.name}</strong>
            <span className="archetype-desc">{a.description}</span>
            <span className="archetype-meta">
              {system === '5e' && rules.classes?.[a.key]
                ? `Кость хитов d${rules.classes[a.key].hit_die} · навыки: ${rules.classes[a.key].skills.map((k) => skillNames[k] ?? k).join(', ')}${rules.classes[a.key].casting ? ' · магия' : ''}`
                : `HP ${a.max_hp} · ${a.abilities.join(' · ')}`}
            </span>
          </button>
        ))}
      </div>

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
        <span className="field-label">Сложность</span>
        <select className="input" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
          {Object.entries(rules.difficulties).map(([key, label]) => (
            <option key={key} value={key}>{label}</option>
          ))}
        </select>
      </label>

      {error && <p className="status status-error">{error}</p>}
      <button className="btn" type="submit" disabled={busy || !name.trim()}>
        {busy ? 'Создаём…' : 'Начать приключение'}
      </button>
    </form>
  )
}

export default CreateCharacter