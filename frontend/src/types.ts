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

export type GameCard =
  | ({ kind: 'check'; ability_name: string; reason: string } & CheckResult)
  | ({ kind: 'damage'; reason: string } & DiceResult)
  | { kind: 'hp'; hp: number; max_hp: number; delta: number; reason: string }
  | { kind: 'item'; action: 'add' | 'remove'; item: string }
  | { kind: 'fact'; key: string; fact: string }

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  cards: GameCard[]
  created_at: string
}

export interface HistoryResponse {
  messages: ChatMessage[]
  model_mode: string
}

export interface VoiceStatus {
  tts_enabled: boolean
  chars_used: number
  char_cap: number
  voice: string
  stt_configured: boolean
}

export type SseEvent =
  | { type: 'delta'; text: string }
  | { type: 'card'; card: GameCard }
  | { type: 'done'; message_id: number; character: CharacterSheet }
  | { type: 'error'; detail: string }