// Thin client for the Dhoop API (PRD §13). VITE_MOCK=1 swaps in fake data.

export type Risk = 'green' | 'amber' | 'red'

export interface ElderInfo {
  name: string
  city: string
  tempNowC: number | null
  tonightMinC: number | null
  coldNight: boolean
  mode: 'night' | 'morning'
  questionHi: string
}

export interface CheckinResult {
  transcript: string
  risk: Risk
  signals: string[]
  reasonEn: string
  replyHi: string
  audioB64: string
  transcriptSource?: string
}

export interface FamilyElder {
  id: string
  name: string
  city: string
  phone?: string
  tonightMinC: number | null
  coldNight: boolean
  last: { risk: Risk; reasonEn: string; at: string } | null
}

export interface FamilyInfo {
  elders: FamilyElder[]
}

export interface CheckinBody {
  elderId: string
  kind: 'night' | 'morning'
  audioKey?: string
  contentType?: string
  transcript?: string
}

export const BASE_URL: string = (import.meta.env.VITE_API_URL as string | undefined) || 'http://localhost:8787'
export const MOCK: boolean = String(import.meta.env.VITE_MOCK ?? '') === '1'

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE_URL + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  })
  if (!res.ok) throw new Error(`${init?.method || 'GET'} ${path} -> ${res.status}`)
  return (await res.json()) as T
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

// ---------------- mock data ----------------
const mockElders: Record<string, { name: string; city: string; min: number; now: number }> = {
  nani: { name: 'Nani', city: 'Lucknow', min: 4, now: 11 },
  dadaji: { name: 'Dadaji', city: 'Amritsar', min: 3, now: 9 },
}
const mockLast: Record<string, FamilyElder['last']> = {
  nani: { risk: 'red', reasonEn: 'Brazier burning in a closed room overnight.', at: new Date().toISOString() },
  dadaji: { risk: 'green', reasonEn: 'Warm, has two blankets, window slightly open.', at: new Date(Date.now() - 3600e3).toISOString() },
}
const istHour = (): number => Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', hour12: false }).format(new Date())) % 24
const mockMode = (): 'night' | 'morning' => (istHour() < 12 ? 'morning' : 'night')

// ---------------- endpoints ----------------
export async function getElder(id: string, forceCold = false): Promise<ElderInfo> {
  if (MOCK) {
    await wait(200)
    const e = mockElders[id] || mockElders.nani
    const mode = mockMode()
    return {
      name: e.name,
      city: e.city,
      tempNowC: e.now,
      tonightMinC: e.min,
      coldNight: true,
      mode,
      questionHi:
        mode === 'morning'
          ? 'सुप्रभात! रात कैसी गुज़री? क्या आपको ठंड लगी? अब तबीयत कैसी है?'
          : `आज रात ${e.min}° होगी। अंगीठी या हीटर कमरे में है? खिड़की थोड़ी खुली है? दो कंबल हैं?`,
    }
  }
  return http<ElderInfo>(`/elder/${encodeURIComponent(id)}${forceCold ? '?forceCold=1' : ''}`)
}

export async function getUploadUrl(elderId: string, contentType: string): Promise<{ url: string; key: string }> {
  if (MOCK) return { url: '', key: '' }
  const r = await http<{ url?: string; key?: string }>('/upload-url', {
    method: 'POST',
    body: JSON.stringify({ elderId, contentType }),
  })
  if (!r.url || !r.key) throw new Error('no upload url')
  return { url: r.url, key: r.key }
}

function normCheckin(r: Record<string, unknown>): CheckinResult {
  const s = (a: string, b: string) => String(r[a] ?? r[b] ?? '')
  return {
    transcript: String(r.transcript ?? ''),
    risk: (String(r.risk ?? 'amber') as Risk),
    signals: Array.isArray(r.signals) ? (r.signals as string[]) : [],
    reasonEn: s('reasonEn', 'reason_en'),
    replyHi: s('replyHi', 'reply_hi'),
    audioB64: String(r.audioB64 ?? ''),
    transcriptSource: r.transcriptSource ? String(r.transcriptSource) : undefined,
  }
}

export async function checkin(body: CheckinBody): Promise<CheckinResult> {
  if (MOCK) {
    await wait(1400)
    const t = (body.transcript || '').toLowerCase()
    const combustion = /angithi|angeethi|अंगीठी|sigri|सिगड़ी|koyla|कोयला|brazier|heater|हीटर|blower|ब्लोअर/.test(t)
    const closed = /band|बंद|closed|khidki|खिड़की|raat bhar|रात भर|\bso\b/.test(t)
    const symptoms = /chakkar|चक्कर|sir dard|सिर दर्द|ulti|उल्टी|saans|सांस|seene|सीने|behosh|ghutan|घुटन/.test(t)
    const red = (combustion && closed) || symptoms
    return {
      transcript: body.transcript || '',
      risk: red ? 'red' : 'green',
      signals: red ? ['closed_room_combustion'] : [],
      reasonEn: red ? 'Brazier in a closed room overnight.' : 'Doing fine.',
      replyHi: red
        ? 'अंगीठी को बाहर रख दीजिए और खिड़की थोड़ी खोल दीजिए। चक्कर आए तो खुली हवा में जाइए और 112 पर फ़ोन कीजिए।'
        : 'बहुत अच्छा। गरम रहिए, कंबल ओढ़कर सोइए। कल सुबह मिलते हैं।',
      audioB64: '',
    }
  }
  const r = await http<Record<string, unknown>>('/checkin', { method: 'POST', body: JSON.stringify(body) })
  return normCheckin(r)
}

export async function getFamily(id: string): Promise<FamilyInfo> {
  if (MOCK) {
    await wait(150)
    return {
      elders: Object.entries(mockElders).map(([eid, e]) => ({
        id: eid,
        name: e.name,
        city: e.city,
        tonightMinC: e.min,
        coldNight: true,
        last: mockLast[eid] ?? null,
      })),
    }
  }
  const r = await http<{ elders?: Array<Record<string, unknown>> }>(`/family/${encodeURIComponent(id)}`)
  const elders = (r.elders || []).map((e) => {
    const last = e.last as Record<string, unknown> | null | undefined
    return {
      id: String(e.id),
      name: String(e.name ?? e.id),
      city: String(e.city ?? ''),
      phone: e.phone ? String(e.phone) : undefined,
      tonightMinC: typeof e.tonightMinC === 'number' ? e.tonightMinC : null,
      coldNight: Boolean(e.coldNight),
      last: last
        ? { risk: String(last.risk) as Risk, reasonEn: String(last.reasonEn ?? last.reason_en ?? ''), at: String(last.at ?? '') }
        : null,
    } as FamilyElder
  })
  return { elders }
}

function demoToken(): string {
  const q = new URLSearchParams(window.location.search).get('token')
  return q || (import.meta.env.VITE_DEMO_TOKEN as string | undefined) || ''
}

export async function demoTrigger(job: 'coldNight' | 'missed', forceCold = true): Promise<{ ok: boolean; details: unknown }> {
  if (MOCK) {
    await wait(500)
    return { ok: true, details: { job, mock: true } }
  }
  const token = demoToken()
  return http('/demo/trigger', {
    method: 'POST',
    headers: token ? { 'X-Demo-Token': token } : {},
    body: JSON.stringify({ job, forceCold }),
  })
}
