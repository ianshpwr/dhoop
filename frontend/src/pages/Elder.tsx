import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { getElder, type ElderInfo } from '../lib/api'
import { Recorder, submitCheckin } from '../lib/recorder'

type SunState = 'idle' | 'listening' | 'thinking' | 'speaking'

const DANGER_RE =
  /(angithi|angeethi|अंगीठी|heater|हीटर|sigri|सिगड़ी|coal|koyla|कोयला)[\s\S]*(band|बंद|khidki|खिड़की)|(band|बंद|khidki|खिड़की)[\s\S]*(angithi|angeethi|अंगीठी|heater|हीटर|sigri|सिगड़ी|coal|koyla|कोयला)|chakkar|चक्कर|sir dard|सिर दर्द|saans|सांस|ghutan|घुटन|behosh|बेहोश/i
const SAFETY_HI =
  'अंगीठी या हीटर को अभी बुझा दीजिए या कमरे से बाहर रख दीजिए। खिड़की थोड़ी खोल दीजिए। चक्कर या सिर दर्द हो तो खुली हवा में जाइए और 112 पर फ़ोन कीजिए।'

const CITY_HI: Record<string, string> = { lucknow: 'लखनऊ', amritsar: 'अमृतसर' }

function Frost() {
  const flakes = useMemo(
    () =>
      Array.from({ length: 28 }, (_, i) => ({
        left: `${(i * 37) % 100}%`,
        size: 3 + ((i * 7) % 5),
        dur: 7 + ((i * 5) % 9),
        delay: -((i * 3) % 11),
        drift: ((i % 2 ? 1 : -1) * (10 + ((i * 11) % 40))) + 'px',
      })),
    [],
  )
  return (
    <div className="frost-layer" aria-hidden="true">
      {flakes.map((f, i) => (
        <span
          key={i}
          className="frost-flake"
          style={{
            left: f.left,
            width: f.size,
            height: f.size,
            animationDuration: `${f.dur}s`,
            animationDelay: `${f.delay}s`,
            ['--drift' as string]: f.drift,
          }}
        />
      ))}
    </div>
  )
}

export default function Elder() {
  const { id = 'nani' } = useParams()
  const [qs] = useSearchParams()
  const demoText = qs.get('demoText') || ''
  const forceCold = qs.get('forceCold') === '1'

  const [info, setInfo] = useState<ElderInfo | null>(null)
  const [err, setErr] = useState('')
  const [state, setState] = useState<SunState>('idle')
  const [reply, setReply] = useState('')
  const [note, setNote] = useState('')
  const rec = useRef<Recorder | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    getElder(id, forceCold)
      .then(setInfo)
      .catch(() => setErr('कनेक्शन नहीं हो पाया'))
  }, [id, forceCold])

  const speak = useCallback((text: string, audioB64: string) => {
    const done = () => setState('idle')
    setState('speaking')
    if (audioB64) {
      const a = new Audio('data:audio/mpeg;base64,' + audioB64)
      audioRef.current = a
      a.onended = done
      a.onerror = done
      a.play().catch(done)
      return
    }
    if ('speechSynthesis' in window && text) {
      const u = new SpeechSynthesisUtterance(text)
      u.lang = 'hi-IN'
      u.onend = done
      u.onerror = done
      window.speechSynthesis.cancel()
      window.speechSynthesis.speak(u)
      return
    }
    window.setTimeout(done, 2500)
  }, [])

  const finish = useCallback(
    async (blob: Blob | null, mime: string, transcript: string) => {
      if (!info) return
      setState('thinking')
      try {
        const r = await submitCheckin(id, info.mode, blob, mime, transcript)
        setReply(r.replyHi)
        speak(r.replyHi, r.audioB64)
      } catch {
        if (transcript && DANGER_RE.test(transcript)) {
          // server unreachable: still give the fixed safety advice
          setReply(SAFETY_HI)
          speak(SAFETY_HI, '')
        } else {
          setNote('फिर से कोशिश कीजिए')
          setState('idle')
        }
      }
    },
    [id, info, speak],
  )

  const onTap = useCallback(async () => {
    if (!info) return
    setNote('')
    if (state === 'thinking') return
    if (state === 'speaking') {
      audioRef.current?.pause()
      window.speechSynthesis?.cancel()
      setState('idle')
      return
    }
    if (state === 'listening') {
      const r = await rec.current?.stop()
      rec.current = null
      await finish(r?.blob ?? null, r?.mime ?? '', r?.transcript ?? '')
      return
    }
    // idle
    setReply('')
    if (demoText) {
      await finish(null, '', demoText)
      return
    }
    try {
      const r = new Recorder()
      await r.start(async () => {
        const out = await rec.current?.stop()
        rec.current = null
        await finish(out?.blob ?? null, out?.mime ?? '', out?.transcript ?? '')
      })
      rec.current = r
      setState('listening')
    } catch {
      setNote('माइक की अनुमति दीजिए')
    }
  }, [info, state, demoText, finish])

  useEffect(() => () => {
    rec.current?.cancel()
    audioRef.current?.pause()
    window.speechSynthesis?.cancel()
  }, [])

  const cityHi = info ? CITY_HI[info.city.toLowerCase()] || info.city : ''
  const temp = info?.tonightMinC
  const label =
    state === 'idle' ? 'बोलने के लिए सूरज दबाइए' : state === 'listening' ? 'सुन रहा हूँ, पूरा होने पर फिर दबाइए' : state === 'thinking' ? 'सोच रहा हूँ' : 'सुनिए'

  return (
    <main
      className={`relative min-h-dvh overflow-hidden night-sky ${info?.mode === 'morning' ? 'morning' : ''} flex flex-col items-center justify-between px-5 py-8 text-cream`}
    >
      {info?.coldNight && <Frost />}

      <header className="relative z-10 text-center">
        {info && (
          <h1 className="font-deva font-bold text-[30px] leading-tight sm:text-[34px]">
            {info.mode === 'morning' ? 'सुप्रभात' : 'आज रात'}
            {temp != null && ` ${Math.round(temp)}°C`} · {cityHi}
          </h1>
        )}
        {info && <p className="mt-1 text-[15px] text-frost">{info.name}</p>}
        {err && <p className="text-[22px]">{err}</p>}
      </header>

      <section className="relative z-10 flex flex-col items-center">
        <div className={`sun-wrap sun-${state}`}>
          <div className="sun-glow" />
          <div className="sun-ring" />
          <div className="sun-ring" />
          <div className="sun-ring" />
          <div className="sun-rays" />
          <div className="sun-core" />
          <button
            className="sun-btn"
            onClick={onTap}
            disabled={!info}
            aria-label={label}
            aria-pressed={state === 'listening'}
          />
        </div>
        <p className="mt-5 text-[16px] text-frost" aria-live="polite">{label}</p>
      </section>

      <footer className="relative z-10 w-full max-w-md text-center min-h-[150px]">
        {reply ? (
          <p className="font-deva text-[24px] leading-snug font-semibold text-cream">{reply}</p>
        ) : (
          info && <p className="font-deva text-[24px] leading-snug font-semibold text-cream">{info.questionHi}</p>
        )}
        {note && <p className="mt-3 text-[18px] text-sun">{note}</p>}
      </footer>
    </main>
  )
}
