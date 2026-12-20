Dhoop — Cold-Night Guardian
Dec 20, 2026 · @BillaPC · WeMakeDevs × AWS Winter Hacks · Submission closes 20 Dec 2026, 23:59 IST


0. TL;DR
Dhoop is a voice check-in for elderly parents who live alone in North Indian cold-wave cities. It only
switches on when the forecast says tonight will be dangerously cold. On those nights the parent taps
one giant sun button and answers a 20-second bedtime question in Hindi or English. Dhoop listens for
winter dangers (an angithi or heater in a closed room, too few blankets, feeling very cold or unwell),
answers out loud in a warm Hindi voice with the safety action, and lights up the family’s dashboard. If
there’s no morning check-in after a cold night, the family gets an email.

One-line pitch: A cold-night guardian that wakes up only when the temperature drops and makes sure
Nani isn’t sleeping next to an angithi with the window shut.


1. Problem
    1.​ Every December and January, people in North India die in their sleep from carbon monoxide
        after burning a coal brazier (angithi) or heater in a closed room. AIIMS autopsy data shows these
        deaths peak in January, and almost every victim was indoors with no ventilation.
    2.​ Elderly parents often live alone while their children work in other cities. The daily call gets
        skipped, and the risky habit (warming the room and sealing it) happens at night, when nobody is
        checking.
    3.​ Existing tools (generic check-in apps, panic buttons) don’t know about the weather and don’t ask
        about the actual winter risks.


2. Users
 Persona                 Who                      Needs                          Interface

 Elder (“Nani”)          65+, lives alone,        Zero setup, no reading, no     One page with one
                         speaks Hindi, low        login                          button, voice in and
                         digital literacy                                        voice out

 Family (“Rohan”)        Adult child in another   Know tonight’s risk at a       Dashboard and email
                         city                     glance, get alerted only       alerts
                                                  when it matters


3. Goals and non-goals
Goals (judged):

    1.​ A full, working, live demo: forecast → cold-night mode → voice check-in → risk → spoken reply
        → dashboard → alert.
    2.​ Clearly winter-specific: the trigger, the questions and the visuals all depend on the cold.
    3.​ Uses AWS heavily, with each service doing a real job (see §8).


                                                                                                        1 / 11
      4.​ Someone outside the team understands it in 5 seconds.

Non-goals (tonight): user accounts and login, phone calls or SMS, native apps, multiple families, medical
diagnosis, IoT CO sensors.


4. MVP features with acceptance criteria
 ID       Feature                   Done when

 F1       Cold-night detection      The job reads the Open-Meteo forecast for each
                                    elder’s city. If tonight’s minimum is at or below
                                    COLD_THRESHOLD_C (default 8), it writes a
                                    COLDNIGHT#date record. ?forceCold=1 forces cold
                                    mode for the demo.

 F2       Elder check-in page       /elder/:id shows one sun button, tonight’s
                                    temperature and the question in Hindi. Tap to record
                                    (max 20 s), tap to stop. The states are idle, listening,
                                    thinking and speaking.

 F3       Speech to text            Audio goes to S3, then an Amazon Transcribe batch
                                    job (hi-IN) produces a transcript. If Transcribe fails,
                                    the browser’s Web Speech API transcript is sent
                                    instead.

 F4       Risk assessment           Bedrock returns the JSON in §14. A keyword safety
                                    floor (§15) can raise the risk level but never lower it.

 F5       Spoken reply              Polly voice Kajal (neural, hi-IN) speaks reply_hi
                                    back. A red reply always includes the safety action
                                    and “call 112” when symptoms are mentioned.

 F6       Family dashboard          /family/:id shows each elder as a sun (green =
                                    bright, amber = foggy, red = dark, no check-in yet =
                                    grey), plus tonight’s minimum, the last check-in
                                    time, a one-line reason and a Call button (tel:). It
                                    polls every 10 s.

 F7       Alerts                    A red risk publishes to SNS immediately. A missed
                                    morning check-in after a cold night (10:00 IST job)
                                    also publishes to SNS. The email subscriber receives
                                    it.

 F8       Demo triggers             POST /demo/trigger {job} runs the coldNight or
                                    missed job on demand, so the video doesn’t depend
                                    on the clock.


5. User flows
Cold-night flow: 19:00 IST scheduler runs → forecast says 4°C → cold night recorded → Nani opens her
bookmarked link → “Aaj raat 4° hogi. Angithi ya heater kamre mein hai? Khidki thodi khuli hai? Do


                                                                                                     2 / 11
kambal hain?” → she answers → transcript → Bedrock decides red (brazier in a closed room) → Kajal
says to put the angithi out or move it outside, open the window, and call 112 if she feels dizzy → the
dashboard turns red → Rohan gets an email.

Morning flow: after a cold night, the page asks “Good morning, did you sleep warm?” If there’s still no
check-in at 10:00, the missed job emails the family.


6. Architecture
 Browser (Amplify Hosting, HTTPS)​
   ├─ Elder page ── MediaRecorder ──► S3 (presigned PUT)​
   └─ Family page ─ polling​
           │​
           ▼​
 Lambda Function URL (api.py, one router, 90 s timeout)​
   ├─ Transcribe batch (hi-IN) ◄── S3 audio​
   ├─ Bedrock Converse (Claude Haiku 4.5) → risk JSON​
   ├─ Polly Kajal → mp3 (base64 in response)​
   ├─ DynamoDB (single table: dhoop)​
   └─ SNS topic → email​
 ​
 EventBridge Scheduler (Asia/Kolkata)​
   ├─ 19:00 → jobs.cold_night → Open-Meteo forecast → DynamoDB​
   └─ 10:00 → jobs.missed       → DynamoDB scan → SNS

Region: us-east-1 for everything. It has Polly neural Kajal, Transcribe hi-IN, every Bedrock model and
Amplify, so you won’t hit region surprises. Latency from India is fine for this demo.


7. Tech stack (final, chosen for the smallest amount of work)
 Layer             Choice                                           Why

 Frontend          Vite + React + TypeScript + Tailwind CSS         Claude Code is fastest here, and it
                                                                    builds to static files

 Hosting           AWS Amplify Hosting, manual deploy               No Git or CI setup; HTTPS is
                   (upload a zip of dist/)                          included, which the microphone
                                                                    requires

 API               One Python 3.12 Lambda behind a Function         No API Gateway and no 29 s
                   URL                                              timeout; CORS is set in the template

 Infra as code     AWS SAM (sam build && sam deploy --              One template.yaml for every
                   guided)                                          resource

 Data              DynamoDB on-demand, single table                 No schema to manage

 Storage           S3 bucket for audio and transcripts              Transcribe reads from it

 Schedules         EventBridge Scheduler via SAM ScheduleV2         Cron in IST
                   with a timezone




                                                                                                         3 / 11
Layer              Choice                                          Why

Alerts             SNS topic with an email subscription            No DLT registration, unlike SMS in
                                                                   India

AI                 Bedrock Converse API, Transcribe, Polly         See §11

SDK                boto3 (already in the Lambda runtime)           No dependency packaging


8. AWS services and what each does
#        Service                                Job in Dhoop

1        Amazon Bedrock                         Reads the transcript, classifies winter risk and writes
                                                the warm Hindi reply

2        Amazon Transcribe                      Hindi and English speech to text

3        Amazon Polly                           Speaks the reply (Kajal, neural, bilingual Hindi and
                                                Indian English)

4        AWS Lambda                             API and the scheduled jobs

5        Amazon DynamoDB                        Elders, cold nights, check-ins

6        Amazon S3                              Audio uploads and transcripts

7        Amazon EventBridge Scheduler           Cold-night job at 19:00 and missed-check-in job at
                                                10:00 IST

8        Amazon SNS                             Family email alerts

9        AWS Amplify Hosting                    Live HTTPS frontend

10       AWS SAM (open source)                  Infrastructure as code. Also counts as an AWS open-
                                                source tool.


9. Free external APIs
API                  Endpoint                                            Key?      Used for

Open-Meteo           https://api.open-meteo.com/v1/forecast?             No        Tonight’s minimum
Forecast             latitude={lat}&longitude={lon}                                and the current
                     &daily=temperature_2m_min,temperature_2m
                                                                                   temperature
                     _max&current=temperature_2m,apparent_tem
                     perature&timezone=Asia/
                     Kolkata&forecast_days=2

Open-Meteo           https://geocoding-api.open-meteo.com/v1/            No        City name to latitude
Geocoding            search?name={city}                                            and longitude (seed
                     &count=1&country_code=IN
                                                                                   script only)




                                                                                                        4 / 11
 API                  Endpoint                                             Key?     Used for

 Open-Meteo Air       https://air-quality-api.open-meteo.com/              No       Optional smog line:
 Quality (stretch)    v1/air-quality?latitude={lat}                                 “keep the morning
                      &longitude={lon}&current=pm2_5,us_aqi
                                                                                    walk short today”

 Browser              built in                                             No       Recording audio
 MediaRecorder

 Browser Web          built in (Chrome)                                    No       Fallback speech to
 Speech API                                                                         text only

Open-Meteo is free for non-commercial use up to 10,000 calls a day and requires CC BY 4.0 attribution.
Add a footer: “Weather data by Open-Meteo.com”. Skip IMD, which has no clean free public API.


10. Keys and access you need to get (and nothing else)
    1.​ AWS credentials: an IAM user or SSO with admin rights on your hackathon account, then aws
        configure (access key ID, secret, region us-east-1). These are the only keys in the project.
    2.​ Bedrock model access: in us-east-1, open the Bedrock console, go to Model catalog, open
        Claude Haiku 4.5 and test it in the playground. The first time you use an Anthropic model, AWS
        asks for a one-time use-case form. Fill it in first, because it can take a few minutes. Copy the
        exact inference profile ID (us.anthropic.claude-haiku-4-5-…) from Inference profiles.
    3.​ SNS email: after deploying, click the confirmation link in your inbox, or no alerts will arrive.
    4.​ Tooling: SAM CLI, Node 20+, Python 3.12, Claude Code.
    5.​ Prize eligibility: AWS Builder Center student verification (you can do this after submitting).

No OpenAI, weather, maps or Twilio keys are needed.


11. Models: options and decision
 Model (on              Strengths                     Weaknesses                  Verdict
 Bedrock)

 Claude Haiku 4.5       Fast, cheap, reliable JSON,   Less nuanced than           CHOSEN. Speed matters
                        understands Hindi and         Sonnet                      because Transcribe
                        Hinglish well                                             already adds 10–20 s

 Claude Sonnet 4.6      Better reasoning and nicer    Slower and costs more       Fallback if Haiku’s Hindi
                        Hindi phrasing                                            reads stiffly. Change one
                                                                                  environment variable

 Claude Opus 4.6 or     Top quality                   Too slow and too much       Skip
 Claude 5 family                                      for a classifier; check
                                                      your region before
                                                      relying on it

 Amazon Nova 2          Cheapest, made by             Hindi quality less          Use it if Anthropic
 Lite                   Amazon, no Anthropic          proven                      access is blocked
                        form


                                                                                                         5 / 11
 Model (on              Strengths                      Weaknesses              Verdict
 Bedrock)

 Amazon Nova            Native speech to speech        Needs bidirectional     Skip; mention as the
 Sonic                                                 streaming, too          roadmap
                                                       complex for 2 hours

 OpenAI GPT-5.6 on      Available in India regions     Not needed              Skip
 Bedrock

 Amazon Transcribe      Speech recognition             10–20 s job time        CHOSEN for speech to
 (hi-IN, batch)                                                                text

 Amazon Polly, Kajal    Bilingual Hindi and Indian     Female voice only       CHOSEN for text to
 (neural)               English, switches language                             speech
                        mid-sentence

Set the model with environment variable MODEL_ID, so switching takes 10 seconds.


12. Data model (DynamoDB table dhoop, PK + SK)
 PK                    SK                            Attributes
 FAMILY#sharma         PROFILE                       name, email, elderIds[]

 ELDER#nani            PROFILE                       name, relation, city, lat, lon, phone, familyId,
                                                     thresholdC

 ELDER#nani            COLDNIGHT#2026-12-20          minTempC, createdAt

 ELDER#nani            CHECKIN#<ISO time>            kind (night or morning), transcript, risk,
                                                     signals[], reasonEn, replyHi, tempC

The seed script creates one family with two elders: Nani in Lucknow and Dadaji in Amritsar.


13. API contract (Function URL, routing in api.py)
 Method and path                    Request                Response
 GET /elder/{id}?                   —                      {name, city, tempNowC, tonightMinC,
 forceCold=1                                               coldNight, mode: "night" or
                                                           "morning", questionHi}

 POST /upload-url                   {elderId,              {url, key} (presigned PUT, valid 5 minutes)
                                    contentType}

 POST /checkin                      {elderId, kind,        {transcript, risk, signals, reasonEn,
                                    audioKey?,             replyHi, audioB64}
                                    contentType?,
                                    transcript?}




                                                                                                      6 / 11
 Method and path                    Request                 Response
 GET /family/{id}                   —                       {elders: [{id, name, city,
                                                            tonightMinC, coldNight, last: {risk,
                                                            reasonEn, at} or null}]}

 POST /demo/trigger                 {job:                   {ok, details}
                                    "coldNight" or
                                    "missed",
                                    forceCold?}

Transcribe format comes from contentType: audio/webm gives webm (Chrome), and audio/mp4 gives
mp4 (Safari). The endpoint uses a transcript if one is sent, so the text-only path works before audio
does.


14. Bedrock prompt and output contract
System prompt:

        You are Dhoop, a caring winter-safety companion for elderly people living alone in North
        India. Tonight’s forecast low is {tonightMinC}°C in {city}. The check-in type is {kind}. Read
        what the elder said and return ONLY JSON matching the schema. Flag winter dangers: a
        coal angithi, sigri, brazier, heater or blower in a closed or unventilated room, especially
        overnight; too little bedding; feeling very cold or shivering; headache, dizziness, nausea,
        breathlessness or chest pain; a fall; not having eaten; loneliness. risk = red if there is a
        combustion source in a closed room OR any CO-poisoning or emergency symptom;
        amber for cold, too little bedding, not eating or loneliness; green otherwise. reply_hi: at
        most 45 words, warm and respectful, in Hindi (Devanagari, simple Hinglish words are
        fine), addressed as ‘aap’. If red, give the concrete action first: put out the angithi or move
        it outside before sleeping, open a window or door slightly, and if she feels dizzy or has a
        headache, go out into fresh air and call 112. Never diagnose. reason_en: one plain
        English line for the family.

Output schema (use Converse tool use / JSON mode):

 {​
   "risk": "green | amber | red",​
   "signals": ["closed_room_combustion", "heater_overnight",
 "insufficient_bedding", "feeling_very_cold", "co_symptoms", "fall_or_injury",
 "not_eaten", "loneliness"],​
   "reason_en": "string",​
   "reply_hi": "string"​
 }

Use temperature 0.2 and max tokens 400. If the JSON doesn’t parse, retry once, then use the safe
default (amber with a generic warm reply).


15. Deterministic safety floor (runs after Bedrock)
This keeps the demo reliable and ensures no danger is missed:




                                                                                                         7 / 11
   1.​ If the transcript contains any of: angithi, अंगीठी, angeethi, sigri, सिगड़ी, koyla,
       कोयला, brazier, heater, हीटर, blower, ब्लोअर and any of: band, बंद, closed, khidki,
       खिड़की, raat bhar, रात भर, so → risk = max(risk, red) and add
       closed_room_combustion.
   2.​ If it contains chakkar, चक्कर, sir dard, सिर दर्द, ulti, उल्टी, saans, सांस, seene,
       सीने, gir, गिर → risk = red.
   3.​ The floor can only raise the risk level, never lower it.


16. UI and design spec
Theme: a winter dusk that turns into sunrise. Colors: night #14213D, frost #CFE8F7, sun #F4A300, ember
red #D7263D, cream #FFF8EC. Fonts: Noto Sans Devanagari for Hindi, plus one warm display serif for
headings.

Elder page (/elder/:id):

   1.​ A full-screen night gradient with falling frost particles (CSS only) when coldNight is true.
   2.​ Top: "आज रात 4°C · लखनऊ" in large text (at least 28 px).
   3.​ Center: the sun button, about 240 px, with a pulsing glow. The states are idle (soft glow),
       listening (rings expand), thinking (sun rotates slowly) and speaking (rays pulse with the audio).
   4.​ Below it, the question in Hindi (at least 22 px). No other controls. Tap targets of at least 64 px.

Family page (/family/:id):

   1.​ A header showing “Cold night tonight” with frost across it when any elder has a cold night.
   2.​ One card per elder: a sun icon showing the state (bright, foggy, dark or grey), name and city,
       tonight’s minimum, the last check-in time, the reason line, a Call button and a red pulsing border
       when the risk is red.
   3.​ An Open-Meteo attribution footer.

Accessibility: WCAG AA contrast, Hindi first with English underneath, works on a ₹8k Android phone in
Chrome.


17. Repo structure
 dhoop/​
   CLAUDE.md            # "Read PRD.md. Python 3.12, boto3 only. us-east-1."​
   PRD.md               # export of this doc​
   README.md            # pitch, architecture, AWS services, demo link, setup​
   backend/​
     template.yaml      # SAM: ApiFn (+FunctionUrl, CORS), ColdNightFn, MissedFn,
 Table, Bucket, Topic, schedules​
     src/api.py         # router​
     src/jobs.py        # cold_night(), missed()​
     src/lib/weather.py # Open-Meteo​
     src/lib/ai.py      # Bedrock Converse + JSON parse​
     src/lib/voice.py   # Transcribe start/poll, Polly synth​
     src/lib/risk.py    # safety floor​
     src/lib/store.py   # DynamoDB helpers​
     seed.py​
   frontend/​
     src/pages/Elder.tsx​
     src/pages/Family.tsx​


                                                                                                        8 / 11
       src/lib/api.ts​
       src/lib/recorder.ts

IAM (in SAM policies): bedrock:InvokeModel on both the inference profile ARN and the underlying
foundation model ARNs (cross-region profiles need both), transcribe:StartTranscriptionJob and
GetTranscriptionJob, polly:SynthesizeSpeech, S3 CRUD on the bucket, DynamoDB CRUD,
sns:Publish.

CORS trap: set CORS only in the Function URL config and do not also add CORS headers in code.
Duplicate headers break the browser.


18. Build plan (21:45 → 23:55)
Build order: get the text-only pipeline working end to end first, then add audio.

 Time (IST)        Track A: backend                                     Track B: frontend (or A continues
                                                                        if solo)

 21:45–21:55       Bedrock access and form, aws configure, SAM          npm create vite, Tailwind,
                   skeleton                                             routes

 21:55–22:30       /checkin with transcript: Bedrock, safety            Elder page UI and sun states
                   floor, Polly, DynamoDB. Deploy. Test with curl.      (mock API)

 22:30–22:50       Add audio: presigned upload, then Transcribe         Recorder, upload, playing the
                   poll                                                 reply

 22:50–23:05       Family endpoint, SNS on red, /demo/trigger,          Family dashboard and polling
                   schedules, seed

 23:05–23:15       Deploy everything; confirm the SNS email             Build, zip dist/, Amplify manual
                                                                        deploy

 23:15–23:25       Smoke test with webapp-testing and a design          Fix the top 3 issues only
                   audit pass

 23:25–23:45       Record the demo video                                README with architecture and
                                                                        services table

 23:45–23:55       Submit (repo, writeup, video)                        Buffer


19. Claude Code setup: skills and tools
 Skill or tool            Source                                     When to use it

 frontend-design          anthropics/claude-code (npx skills         Before writing UI: sets a deliberate
                          add anthropics/claude-code --              design direction instead of generic AI
                          skill frontend-design)                     styling

 Your design-audit skill your pick                                   After the UI exists: audit against §16




                                                                                                         9 / 11
 Skill or tool              Source                                     When to use it

 accessibility-review       Anthropic design plugin                    Elder page: contrast and tap-target
 and design-critique                                                   check

 webapp-testing             anthropics/skills (/plugin                 Playwright smoke test of both pages
                            marketplace add anthropics/                before recording
                            skills, then /plugin install
                            example-skills@anthropic-agent-
                            skills)

 AWS Documentation          awslabs/mcp                                Look up SAM and boto3 details
 and AWS Serverless                                                    without guessing
 MCP servers

Install no more than this. Every extra skill costs context and time. Put the PRD in the repo as PRD.md and
have CLAUDE.md point to it.


20. Demo video script (3:00 max)
 Time            Shot                                    Say

 0:00–0:20       Headline montage, then the title        In one January, 15 people in Delhi died from
                 card                                    angithi smoke in closed rooms. Many were alone.

 0:20–0:40       Trigger the cold-night job; frost       Dhoop only wakes up when the forecast turns
                 appears                                 dangerous: 4°C tonight in Lucknow.

 0:40–1:30       Elder page: Nani says “Haan beta,       Kajal replies in Hindi with the safety action.
                 angithi jala ke so rahi hoon, khidki
                 band hai”

 1:30–2:00       Family dashboard turns red; the         Rohan, 1,800 km away, knows within seconds.
                 email arrives

 2:00–2:20       Trigger the missed job; the             And if she doesn’t answer after a cold night, he
                 morning alert arrives                   hears about it.

 2:20–2:50       Architecture slide (§6)                 Ten AWS services, each with a real job.

 2:50–3:00       Sunrise end card                        Dhoop: so every winter night ends in morning sun.


21. Submission checklist
    1.​ Public repo with a README: pitch, architecture, AWS services table, setup steps, live URL.
    2.​ Writeup: problem → solution → AWS → what’s next (Nova Sonic phone calls, CO sensor
        integration, NGO elder networks).
    3.​ Demo video under 3 minutes on YouTube (unlisted), linked.
    4.​ Live Amplify URL working in an incognito window.
    5.​ Open-Meteo attribution visible.



                                                                                                            10 / 11
22. Risks and fallbacks
Risk                                           Fallback

Anthropic access form delayed                  Set MODEL_ID to Nova 2 Lite

Transcribe slow or failing on webm             Send the Web Speech API transcript (frontend
                                               already supports it)

Real temperature above the threshold tonight   forceCold=1 and /demo/trigger

SNS email not arriving                         Confirm the subscription; check spam; show the
                                               dashboard alert instead

Microphone blocked                             Must be HTTPS (Amplify) or localhost

Lambda timeout on Transcribe                   Function timeout 90 s; poll every 1.5 s


23. What to cut first if you’re behind
  1.​ Air-quality line (stretch goal)
  2.​ Frost particles and animations (keep the static theme)
  3.​ EventBridge schedules (keep /demo/trigger, and describe the schedule in the README)
  4.​ Transcribe (switch to the Web Speech fallback, but say “Transcribe-ready”)
  5.​ Never cut: Bedrock risk, Polly voice, the dashboard, the live URL, the video




                                                                                                11 / 11
