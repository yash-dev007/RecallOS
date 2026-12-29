[Guide](Guide.md) / Sarvam integration

# Which work goes to Sarvam?

The [Python client](../apps/api/app/services/sarvam/client.py) chooses a local response or a live request. The table describes paths and model defaults in this project. Account access and live output quality need separate verification.

| Task | Mock behavior | Live model and POST path |
|---|---|---|
| Explain, generate questions, grade and follow up | Templates and local exercises | `sarvam-105b` at `/v2/chat/completions` |
| Translate | Marathi glossary. Every other Indian language gets a native-script mock label and the original text. | `mayura:v1` at `/translate` |
| Read aloud | Browser speech if available | `bulbul:v4-pro` at `/text-to-speech` |
| Turn speech into text | Editable placeholder | `saaras:v4` at `/speech-to-text` |
| Draft notes and questions | Sample text | `dictate-v1` at `/v2/dictate` |
| Index and search new books | Local embeddings | `embeddinggemma-2` at `/v2/embeddings` |
| Read every PDF page | Extract local text and flag sparse pages | Sarvam Vision at `/doc-ai/v1/job/parse` |

## Supported languages

The app supports 11 languages end to end: English (`en-IN`) plus Bengali (`bn-IN`), Gujarati (`gu-IN`), Hindi (`hi-IN`), Kannada (`kn-IN`), Malayalam (`ml-IN`), Marathi (`mr-IN`), Odia (`od-IN`), Punjabi (`pa-IN`), Tamil (`ta-IN`) and Telugu (`te-IN`). The web list is in [`format.ts`](../apps/web/src/lib/format.ts); the API mirror is [`languages.py`](../apps/api/app/languages.py), and requests outside this set are rejected with HTTP 422. PDF upload additionally accepts Sarvam Vision's generic `indic` OCR mode.

The same codes are sent to Mayura (translation), Bulbul (speech), the tutor model (explanations) and Vision Parse (the book's PDF language). Live speech-to-text and Dictate still rely on automatic language detection, so a recording's stored language label may not match what was spoken. Browser read-aloud in mock mode uses the device's voices and may not have one for every language.

## Dictate a note or question

Open **Library → Add text** or the reading tutor. Choose **Dictate note** or, in the tutor, **Dictate question**. Stop recording within 29 seconds; the recorder shows live amplitude bars and a 29-second progress bar, and the button shows a spinner while waiting for the microphone or transcription. The editable draft opens in a textarea so you can fix wording before inserting or discarding it. Inserting appends to what you typed.

The server sends a clip with purpose-specific formatting instructions to [Dictate](https://docs.sarvam.ai/api-reference/dictate/clip). The request uses automatic language detection and preserves mixed-language speech. No book passages are attached. `degraded` is true only when the provider reports a degraded result (boolean `false` is handled correctly). Dictate drafts stay in the form and do not create a `VoiceSession`; Brain Test transcription does save the original transcript. Dictation is throttled at 4 requests / 15 s and 30 / 10 min per account (transcription 6 / 15 s and 40 / 10 min). If recording fails or the limit is hit, the server's message is shown and you can still type.

## From microphone to Brain Test answer

```mermaid
sequenceDiagram
    participant R as Reader
    participant B as Browser
    participant A as API
    participant S as Sarvam
    R->>B: Record a short answer
    B->>A: Upload the recording
    A->>S: Transcribe in live mode
    S-->>A: Transcript
    A->>A: Save original transcript
    A-->>B: Editable text
    R->>B: Correct and submit
    B->>A: Send confirmed text for evaluation
```

The browser stops recording at about 29 seconds. The server caps audio at 10 MB. Its live transcription request sends the file, model and mode, leaving language detection to the service. The Brain Test screen omits the language query parameter, so the API records the default `mr-IN` for that upload. This label cannot tell you which language the person spoke.

The separate WebSocket route buffers bytes until the client sends `{"type":"end"}`. Partial messages report byte counts. It requests one final transcription. The Brain Test screen uses a recording upload.

## Enable live mode

Use non-sensitive sample content for the first check. Live calls can use provider credits. Edit the project-root `.env` on the server.

```dotenv
AI_PROVIDER_MODE=live
SARVAM_API_KEY=replace_with_your_private_key
SARVAM_LLM_MODEL=sarvam-105b
SARVAM_STT_MODEL=saaras:v4
SARVAM_TRANSLATION_MODEL=mayura:v1
SARVAM_TTS_MODEL=bulbul:v4-pro
SARVAM_TTS_DEFAULT_SPEAKER=aparna_en_edtech
```

Restart the API and any separate worker. If you upgraded an existing installation, check both the server environment and `.env`. Exported settings take priority. The client sends the key in `api-subscription-key` to `https://api.sarvam.ai` by default. See [the example configuration](../.env.example) for overrides. Keep secrets out of browser settings.

## Read aloud with Bulbul v4 Pro

Sarvam must enable Pro for your account. RecallOS uses the [Bulbul v4 Pro REST API](https://sarvam-preview-01a2a6dd-b898-7320-b77f-85dbd2eaa570.docs.buildwithfern.com/api/api-guides-tutorials/text-to-speech/bulbul-v4-pro) through its existing HTTP client. No additional SDK is needed.

1. The reader sends the tutor reply in its selected language. Brain Test sends the question in English.
2. The server uses the request’s `speaker`, then `SARVAM_TTS_DEFAULT_SPEAKER`, then `aparna_en_edtech` (Aparna's teaching persona; the plain id `aparna` is rejected by Sarvam). Onboarding and Settings offer curated Aparna personas from `TTS_VOICES` in [`format.ts`](../apps/web/src/lib/format.ts), including the server default.
3. Synthesis uses lively teacher prosody: `pitch: 0.18`, `pace: 1.18`, `loudness: 1.15`, `temperature: 0.9`, plus a warm, enthusiastic tutor prompt with natural exclamations. The server divides text into requests of up to 500 characters each, including tags. Each request has a 90-second timeout. Playback starts after the server joins all clips into one WAV, so long passages can take longer.
4. The landing page calls the public `POST /voice/sample` endpoint, which synthesizes only the fixed whale passage and caches one WAV per language. `POST /voice/speak` caches identical text/language/voice results in an LRU and throttles synthesis per account (3 burst / 10 s, 20 / 5 min).

If Sarvam denies access, the API returns HTTP 502. It does not switch to Flash or browser speech. Browser speech is available in development mock mode. Listen buttons show a spinner while generating audio and switch to a Stop control during playback; duplicate requests are prevented client-side as well as by the server limits.

## Verify live access

After [installing the API dependencies](deployment.md#local-setup), run the diagnostic from `apps/api`.

```powershell
uv run --no-sync python -m app.diagnostics
```

[Diagnostics](../apps/api/app/diagnostics.py) try English and Marathi chat, translation, Marathi speech synthesis and transcription of silence. A successful request cannot demonstrate pronunciation or recognition accuracy. Streaming and document parsing have no live probe here. Test those separately with permitted samples.

## Implementation limits

- The tutor requests automatic source detection with [Mayura](https://docs.sarvam.ai/api/api-guides-tutorials/models/mayura). Each translation request contains up to 1,000 characters. Choose any supported target language in the reader.
- Choose the PDF language in the library. Live uploads send all pages in batches of up to 20 to [Vision Parse](https://docs.sarvam.ai/api-reference/doc-ai/job/parse). The client polls each job for up to ten minutes and orders [JSON results](https://docs.sarvam.ai/doc-ai/parse/response-format) by page number and block reading order. Partial jobs, missing pages and wholly empty results fail before indexing. Retry resends the full book and can incur additional charges. Existing books are unchanged.
- A live failure can return HTTP 502. The browser speech fallback belongs to mock mode. To return to local demonstrations, set `AI_PROVIDER_MODE=mock` in development and restart.
- Production settings reject mock mode. [Testing](testing.md) separates local results from live checks.
