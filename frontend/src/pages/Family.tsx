import { useCallback, useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { demoTrigger, getFamily, type FamilyElder } from '../lib/api'

// Placeholder numbers, used only when the API sends no phone for a known elder.
const PHONES: Record<string, string> = { nani: '+910000000001', dadaji: '+910000000002' }

type SunKind = 'bright' | 'foggy' | 'dark' | 'grey'
const kindOf = (e: FamilyElder): SunKind =>
  !e.last ? 'grey' : e.last.risk === 'red' ? 'dark' : e.last.risk === 'amber' ? 'foggy' : 'bright'

const KIND_TEXT: Record<SunKind, { hi: string; en: string; cls: string }> = {
  bright: { hi: 'सब ठीक', en: 'Bright', cls: 'text-[#7de3a0]' },
  foggy: { hi: 'ध्यान दें', en: 'Foggy', cls: 'text-[#ffc94d]' },
  dark: { hi: 'तुरंत फ़ोन करें', en: 'Dark', cls: 'text-[#ff8a98]' },
  grey: { hi: 'अभी बात नहीं हुई', en: 'No check-in yet', cls: 'text-[#b7c0d1]' },
}

function istTime(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return '—'
  return (
    d.toLocaleString('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: 'numeric',
      month: 'short',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }) + ' IST'
  )
}

function MiniSun({ kind }: { kind: SunKind }) {
  return (
    <div className={`sun-mini ${kind}`} role="img" aria-label={KIND_TEXT[kind].en}>
      <div className="rays" />
      <div className="core" />
    </div>
  )
}

export default function Family() {
  const { id = 'sharma' } = useParams()
  const [qs] = useSearchParams()
  const showDemo = qs.get('demo') === '1'
  const [elders, setElders] = useState<FamilyElder[] | null>(null)
  const [err, setErr] = useState(false)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const r = await getFamily(id)
      setElders(r.elders)
      setErr(false)
    } catch {
      setErr(true)
    }
  }, [id])

  useEffect(() => {
    load()
    const t = window.setInterval(load, 10_000)
    return () => window.clearInterval(t)
  }, [load])

  const run = async (job: 'coldNight' | 'missed') => {
    setBusy(true)
    setMsg('')
    try {
      const r = await demoTrigger(job, true)
      setMsg(r.ok ? 'Done' : 'Job reported a problem')
      await load()
    } catch {
      setMsg('Could not reach the server')
    } finally {
      setBusy(false)
    }
  }

  const cold = !!elders?.some((e) => e.coldNight)

  return (
    <div className="family-bg min-h-dvh text-cream">
      <header className={`${cold ? 'frost-header' : ''} px-5 pt-8 pb-6 text-center`}>
        <h1 className="font-display text-[32px] font-bold text-cream">{cold ? 'Cold night tonight' : 'Tonight looks mild'}</h1>
        <p className="font-deva text-[20px] text-frost mt-1">{cold ? 'आज रात ठंड है' : 'आज रात मौसम ठीक है'}</p>
      </header>

      <main className="mx-auto max-w-xl px-4 pb-10 pt-4 space-y-4">
        {err && !elders && <p className="text-center text-[18px]">Could not load. Retrying…</p>}
        {!elders && !err && <p className="text-center text-frost">Loading…</p>}
        {elders?.map((e) => {
          const kind = kindOf(e)
          const phone = e.phone || PHONES[e.id] || ''
          return (
            <article
              key={e.id}
              className={`rounded-2xl bg-[#1f3159] p-4 border-2 ${kind === 'dark' ? 'border-ember card-red' : 'border-[#34497a]'}`}
            >
              <div className="flex items-center gap-4">
                <MiniSun kind={kind} />
                <div className="min-w-0 flex-1">
                  <h2 className="font-display text-[24px] font-bold leading-tight">{e.name}</h2>
                  <p className="text-[15px] text-frost">{e.city}</p>
                </div>
                <div className="text-right">
                  <p className="font-display text-[26px] font-bold leading-none">{e.tonightMinC != null ? `${Math.round(e.tonightMinC)}°C` : '—'}</p>
                  <p className="text-[12px] text-frost">tonight's low</p>
                </div>
              </div>

              <p className={`mt-3 font-deva text-[18px] font-semibold ${KIND_TEXT[kind].cls}`}>
                {KIND_TEXT[kind].hi} <span className="text-[13px] font-normal text-frost">· {KIND_TEXT[kind].en}</span>
              </p>
              <p className="mt-1 text-[16px] text-cream">{e.last ? e.last.reasonEn : 'Waiting for the first check-in.'}</p>
              <p className="mt-1 text-[13px] text-frost">Last check-in: {e.last ? istTime(e.last.at) : 'none yet'}</p>

              {phone && (
                <a
                  href={`tel:${phone}`}
                  className="mt-4 flex min-h-[56px] items-center justify-center rounded-xl bg-sun text-night font-bold text-[18px] active:opacity-80"
                >
                  Call {e.name} · फ़ोन करें
                </a>
              )}
            </article>
          )
        })}

        {showDemo && <section className="pt-6 text-center">
          <p className="text-[12px] uppercase tracking-wider text-[#9fb0cf]">Demo controls</p>
          <div className="mt-2 flex flex-wrap justify-center gap-2">
            <button
              disabled={busy}
              onClick={() => run('coldNight')}
              className="min-h-[44px] rounded-lg border border-[#4a5f90] px-3 text-[13px] text-frost disabled:opacity-50"
            >
              Run cold-night job
            </button>
            <button
              disabled={busy}
              onClick={() => run('missed')}
              className="min-h-[44px] rounded-lg border border-[#4a5f90] px-3 text-[13px] text-frost disabled:opacity-50"
            >
              Run missed-check-in job
            </button>
          </div>
          {msg && <p className="mt-2 text-[13px] text-frost" aria-live="polite">{msg}</p>}
        </section>}

        <footer className="pt-4 text-center text-[12px] text-[#9fb0cf]">
          <a className="underline" href="https://open-meteo.com/" target="_blank" rel="noreferrer">
            Weather data by Open-Meteo.com
          </a>
        </footer>
      </main>
    </div>
  )
}
