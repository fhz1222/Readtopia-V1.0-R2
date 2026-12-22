import { json, request } from './api'
import type { Anchor } from './anchors'

export type Crop = 'sunflower' | 'carrot'
export const crops = {
  sunflower: { name: '向日葵', icon: '🌻', price: 6, minutes: 15 },
  carrot: { name: '胡萝卜', icon: '🥕', price: 4, minutes: 5 },
}
export type Animal = {
  id: string; name: string; species: string; condition: string; points: number | null
  color: string; feedback: string; story: string; welcome: string
}
export type HomeState = {
  balance: number; now: number; reading: number; carry: number; reading_sunshine: number; free_seed: boolean
  inventory: Record<Crop | 'flowers' | 'carrots', number>
  plots: ({ crop: Crop; id: string; matures: number } | null)[]
  sunflower_remaining: number; companion: string | null; companion_seconds: number
  animals: Animal[]; bookmark_owned: boolean; bookmark_style: string
  ribbon: { sha: string; page: number; top: number } | null
  notice?: string
}
export type HomeCard = { id: number; title: string; anchor: Anchor; prompt: string; seen: boolean }
export type GameAction = {
  action: string; item?: string; plot?: number; planting?: string
  sha?: string; card?: number; page?: number | null; start?: number; end?: number
}

export function homeAction(data: GameAction, id: string = crypto.randomUUID()) {
  return json<HomeState>('/home/actions', 'POST', { ...data, id })
}

export async function readingPulse(
  data: { tab: string; sha: string; active: boolean; active_until: number }
) {
  const response = await request('/home/reading', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data), keepalive: true,
  })
  return response.json() as Promise<HomeState>
}
