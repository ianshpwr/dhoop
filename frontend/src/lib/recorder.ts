// Voice capture: MediaRecorder (max 20 s) + Web Speech API transcript in parallel.
import { checkin, getUploadUrl, type CheckinResult } from './api'

export const MAX_MS = 20_000

// Minimal typing for the (vendor-prefixed) Web Speech API.
interface SpeechRecLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
}

function pickMime(): string {
  if (typeof MediaRecorder === 'undefined') return ''
  for (const m of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']) {
    if (MediaRecorder.isTypeSupported(m)) return m
  }
  return ''
}

export class Recorder {
  private stream: MediaStream | null = null
  private mr: MediaRecorder | null = null
  private chunks: Blob[] = []
  private sr: SpeechRecLike | null = null
  private heard = ''
  private timer: number | null = null
  private mime = ''
  private stopped: Promise<void> | null = null

  static supported(): boolean {
    return typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined'
  }

  /** Start recording. onAutoStop fires if the 20 s limit is hit. */
  async start(onAutoStop: () => void): Promise<void> {
    this.chunks = []
    this.heard = ''
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    this.mime = pickMime()
    this.mr = this.mime ? new MediaRecorder(this.stream, { mimeType: this.mime }) : new MediaRecorder(this.stream)
    this.mime = this.mr.mimeType || this.mime || 'audio/webm'
    this.mr.ondataavailable = (e) => {
      if (e.data.size) this.chunks.push(e.data)
    }
    this.stopped = new Promise((res) => {
      this.mr!.onstop = () => res()
    })
    this.mr.start()
    this.startSpeech()
    this.timer = window.setTimeout(onAutoStop, MAX_MS)
  }

  private startSpeech() {
    const w = window as unknown as { SpeechRecognition?: new () => SpeechRecLike; webkitSpeechRecognition?: new () => SpeechRecLike }
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition
    if (!Ctor) return
    try {
      const sr = new Ctor()
      sr.lang = 'hi-IN'
      sr.continuous = true
      sr.interimResults = false
      sr.onresult = (e) => {
        for (let i = e.resultIndex; i < e.results.length; i++) {
          if (e.results[i].isFinal) this.heard += ' ' + e.results[i][0].transcript
        }
      }
      sr.onerror = () => {}
      sr.onend = () => {}
      sr.start()
      this.sr = sr
    } catch {
      this.sr = null
    }
  }

  /** Stop and return the audio blob plus any transcript the browser heard. */
  async stop(): Promise<{ blob: Blob | null; mime: string; transcript: string }> {
    if (this.timer) window.clearTimeout(this.timer)
    this.timer = null
    try {
      this.sr?.stop()
    } catch {
      /* ignore */
    }
    if (this.mr && this.mr.state !== 'inactive') this.mr.stop()
    await this.stopped
    this.stream?.getTracks().forEach((t) => t.stop())
    // give the speech engine a moment to flush its final result
    await new Promise((r) => setTimeout(r, 400))
    const blob = this.chunks.length ? new Blob(this.chunks, { type: this.mime }) : null
    return { blob, mime: this.mime.split(';')[0], transcript: this.heard.trim() }
  }

  cancel() {
    if (this.timer) window.clearTimeout(this.timer)
    try {
      this.sr?.stop()
    } catch {
      /* ignore */
    }
    if (this.mr && this.mr.state !== 'inactive') this.mr.stop()
    this.stream?.getTracks().forEach((t) => t.stop())
  }
}

/** Upload audio if possible, then POST /checkin. Falls back to transcript only. */
export async function submitCheckin(
  elderId: string,
  kind: 'night' | 'morning',
  blob: Blob | null,
  mime: string,
  transcript: string,
): Promise<CheckinResult> {
  let audioKey: string | undefined
  if (blob && blob.size > 0) {
    try {
      const { url, key } = await getUploadUrl(elderId, mime)
      const put = await fetch(url, { method: 'PUT', headers: { 'Content-Type': mime }, body: blob })
      if (put.ok) audioKey = key
    } catch {
      audioKey = undefined // local mode / no S3: transcript only
    }
  }
  return checkin({
    elderId,
    kind,
    transcript: transcript || undefined,
    ...(audioKey ? { audioKey, contentType: mime } : {}),
  })
}
