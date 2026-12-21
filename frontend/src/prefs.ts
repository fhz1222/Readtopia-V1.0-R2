import { create } from 'zustand'

type Preferences = {
  zoom: number
  rotation: number
  zoomBy: (amount: number) => void
  rotate: () => void
  reset: () => void
}

export const usePreferences = create<Preferences>((set) => ({
  zoom: 1,
  rotation: 0,
  zoomBy: (amount) => set(({ zoom }) => ({ zoom: Math.min(2, Math.max(0.6, Math.round((zoom + amount) * 10) / 10)) })),
  rotate: () => set(({ rotation }) => ({ rotation: (rotation + 90) % 360 })),
  reset: () => set({ zoom: 1, rotation: 0 }),
}))
