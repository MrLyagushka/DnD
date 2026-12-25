export interface Archetype {
  key: string
  name: string
  description: string
  stats: Record<string, number>
  max_hp: number
  abilities: string[]
  inventory: string[]
}

export interface Rules {
  abilities: Record<string, string>
  difficulties: Record<string, string>
  archetypes: Archetype[]
}

export interface CharacterSheet {
  id: number
  name: string
  archetype: string
  archetype_name: string
  backstory: string
  difficulty: string
  stats: Record<string, number>
  modifiers: Record<string, number>
  hp: number
  max_hp: number
  level: number
  xp: number
  abilities: string[]
  inventory: string[]
}

export interface CheckResult {
  ability: string
  rolls: number[]
  kept: number
  modifier: number
  total: number
  dc: number
  success: boolean
  critical: boolean
  fumble: boolean
}

export interface DiceResult {
  notation: string
  rolls: number[]
  modifier: number
  total: number
}

export type RollResponse =
  | { kind: 'check'; result: CheckResult; ability_name: string }
  | { kind: 'dice'; result: DiceResult }